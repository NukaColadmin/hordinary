using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace Hordinary.AI.Instructions;

/// <summary>
/// Le contrat d'API entre le jeu et le service de langage (livrables 15 et 18).
///
/// <para>
/// La version 2 (livrable 18) retire le vocabulaire de la requete. Le jeu envoyait tout le digest,
/// glossaire compris : un appelant qui n'etait pas le jeu pouvait donc reecrire le sens d'un symbole
/// (« <c>armed</c> : le survivant tient l'objet de la mission ») et le service le donnait au modele
/// tel quel — LLM05, empoisonnement du contexte. Le vocabulaire statique est desormais un artefact
/// <b>empaquete avec le service</b> (<c>service/app/domain/vocabulary.json</c>, genere par la suite
/// .NET), et la requete n'en cite que l'empreinte. Une empreinte qui differe est un refus explicite,
/// jamais une substitution silencieuse.
/// </para>
/// </summary>
public static class InstructionContract
{
    /// <summary>
    /// La version du contrat. Le service refuse toute autre valeur avant le moindre appel au
    /// fournisseur : un client d'une autre generation ne doit pas etre traduit « a peu pres ».
    /// </summary>
    public const string Version = "hordinary-instruction/2";
}

/// <summary>
/// Ce que la partie ajoute au vocabulaire statique : les objets dynamiques et les contraintes actives.
///
/// <para>
/// Les deux sont bornes et valides par le service (type connu, contrainte dans la grammaire). Le
/// domaine livre n'a aujourd'hui aucun objet dynamique — ses noms de lieux sont des constantes — et
/// la liste part vide ; le champ existe pour que le jour ou la carte nommera ses batiments dans le
/// vocabulaire, ils arrivent types et comptes, et non glisses dans un glossaire libre.
/// </para>
/// </summary>
public sealed record InstructionContext(
    IReadOnlyList<DigestObject> Objects,
    IReadOnlyList<string> ActiveConstraints)
{
    public static InstructionContext Of(IEnumerable<TacticalConstraint>? active, IEnumerable<DigestObject>? objects = null)
        => new([.. objects ?? []], [.. active?.Select(constraint => constraint.Text) ?? []]);
}

/// <summary>Ce que le jeu envoie au service : une phrase, une graine, et l'identite de ce qui la traduit.</summary>
/// <param name="Seed">
/// La graine de la mission. Elle ne sert pas au modele mais au cache : deux parties differentes ne
/// partagent pas une traduction, meme phrase pour meme phrase, parce que le vocabulaire nommable
/// depend de la carte tiree.
/// </param>
/// <param name="DeadlineMs">
/// Le temps qui reste au jeu avant d'afficher un repli, mesure au depart de la requete. Le service
/// ne l'allonge jamais : il s'en sert pour raccourcir sa propre limite et ne pas entamer un appel
/// facture dont la reponse n'aurait plus personne pour la lire.
/// </param>
/// <param name="RequestId">Un identifiant de correlation des journaux, sans rien de la phrase.</param>
/// <param name="ExpiresAtMs">
/// L'instant d'expiration, en millisecondes Unix (revue du livrable 18). <c>DeadlineMs</c> est un
/// delai relatif, et le service le faisait repartir a la reception : une requete retenue 300 ms avant
/// son admission, avec 200 ms restants, a encore declenche un appel facture. Un instant ne repart pas.
/// Le service garde sa propre borne et prend la plus courte des deux ; jeu et service partagent la
/// machine (<c>127.0.0.1</c>), donc la meme horloge murale.
/// </param>
public sealed record InstructionRequest(
    string ContractVersion,
    string RequestId,
    string VocabularyHash,
    string Utterance,
    int Seed,
    int MaxChars,
    int DeadlineMs,
    InstructionContext Context,
    long? ExpiresAtMs = null)
{
    public string ToJson() => JsonSerializer.Serialize(this, InstructionJson.Options);
}

/// <summary>La contrainte telle que le service la rend : jamais du PDDL, jamais du texte libre.</summary>
/// <param name="Form">L'une des cinq formes de la grammaire fermee.</param>
/// <param name="Predicate">Le fait exige, pour les trois formes qui en portent un.</param>
/// <param name="ActionClass">Le schema (<c>ForceDoor</c>) ou la classe (<c>enter:building</c>).</param>
/// <param name="Factor">
/// Le multiplicateur de <c>penalize</c>. Il ne figurait pas au contrat initial de la specification, et
/// son absence rendait la cinquieme forme intraduisible : « evitez de forcer les portes » n'a pas de
/// sens sans un <c>k</c>. Le portillon 1 le borne par <c>instructions.min_penalty</c> et
/// <c>max_penalty</c>, donc le rendre libre ici ne libere rien.
/// </param>
public sealed record ServiceConstraint(
    string Form,
    string? Predicate = null,
    string? ActionClass = null,
    float? Factor = null)
{
    /// <summary>
    /// La contrainte reecrite dans la grammaire fermee, telle que <see cref="ConstraintGrammar"/> la
    /// relit. Rien n'est verifie ici : le texte produit peut parfaitement citer un predicat
    /// inexistant, et c'est le portillon 1 qui le refusera. La separation est voulue — ce code met en
    /// forme, il ne valide pas, et il n'y a donc qu'un seul endroit ou une validation peut manquer.
    /// </summary>
    public string? ToGrammar() => Form?.Trim().ToLowerInvariant() switch
    {
        "require_before" when Predicate is not null && ActionClass is not null => $"require_before({Predicate}, {ActionClass})",
        "require_after" when Predicate is not null && ActionClass is not null => $"require_after({Predicate}, {ActionClass})",
        "forbid" when ActionClass is not null => $"forbid({ActionClass})",
        "require_always" when Predicate is not null => $"require_always({Predicate})",
        "penalize" when ActionClass is not null && Factor is { } factor => $"penalize({ActionClass}, {factor.ToString("R", CultureInfo.InvariantCulture)})",
        _ => null,
    };

    public override string ToString() => ToGrammar() ?? $"{Form} (incomplet)";
}

/// <summary>Le compte des jetons d'un appel, tel que le fournisseur le rend.</summary>
public sealed record ServiceTokens(int Prompt = 0, int Completion = 0);

/// <summary>
/// La reponse du service (noeud <c>project</c>).
///
/// <para>
/// Deux statuts, et deux seulement : <c>constraint</c> et <c>rejected</c>. Le service ne renvoie
/// jamais de patch de domaine, jamais de PDDL, jamais de JSON d'action.
/// </para>
///
/// <para>
/// <b>Aucun texte du modele n'est lu.</b> Le contrat portait un <c>message</c> et une
/// <c>rationale</c>, rediges par le modele et affiches au joueur : une injection pouvait donc ecrire a
/// l'ecran ce qu'elle voulait (LLM10). Les deux champs ne sont plus deserialises — un champ inconnu est
/// ignore — et un refus s'affiche a partir du libelle local de sa famille
/// (<see cref="RefusalLabels"/>). Le message du modele n'a donc pas de chemin jusqu'a l'affichage :
/// il n'y a pas de propriete ou le ranger.
/// </para>
///
/// <para>
/// <c>status: "constraint"</c> ne veut pas dire « appliquee » : c'est une proposition, que le joueur
/// confirme (<see cref="InstructionProposals"/>) et que les portillons revalident.
/// </para>
/// </summary>
public sealed record InstructionReply
{
    public const string StatusConstraint = "constraint";
    public const string StatusRejected = "rejected";

    [JsonRequired]
    public string Status { get; init; } = StatusRejected;

    public ServiceConstraint? Constraint { get; init; }

    /// <summary>La famille du refus : <c>preference_not_constraint</c>, <c>out_of_scope</c>…</summary>
    public string? Reason { get; init; }

    public string? Model { get; init; }

    [JsonPropertyName("latency_ms")]
    public int LatencyMs { get; init; }

    public ServiceTokens? Tokens { get; init; }

    [JsonPropertyName("cost_usd")]
    [JsonRequired]
    public double CostUsd { get; init; }

    /// <summary>
    /// L'identite de la politique de traduction qui a produit la reponse : prompt, modele, reglages,
    /// juge. Le cache du jeu en fait un terme de sa cle — une proposition jugee n'est pas la meme
    /// proposition qu'une proposition non jugee, meme phrase pour meme phrase.
    /// </summary>
    [JsonPropertyName("policy_id")]
    public string? PolicyId { get; init; }

    /// <summary>
    /// Le verdict du juge de fidelite (livrable 17) : <c>off</c>, <c>approved</c>, <c>vetoed</c> ou
    /// <c>unavailable</c>. Une reponse <c>unavailable</c> n'entre jamais au cache : servie plus tard
    /// sous une politique jugee, elle passerait pour une proposition que personne n'a jugee.
    /// </summary>
    public string? Judge { get; init; }

    public bool Accepted => Status == StatusConstraint && Constraint is not null;

    /// <summary>
    /// Lit une reponse et la rejette si elle sort du contrat. <c>null</c> veut dire « hors contrat » :
    /// le courtier n'en lit rien de plus, et aucune contrainte n'en sort.
    ///
    /// <para>
    /// Le controle porte sur tout ce que le jeu consomme : le statut, la forme, les symboles (jeu de
    /// caracteres et longueur), le multiplicateur, le cout (fini, positif ou nul), les compteurs et
    /// l'identite de la politique. Un cout negatif creditait la session ; un cout non fini rendait le
    /// plafond inoperant. Les deux font desormais de la reponse entiere une reponse hors contrat.
    /// </para>
    /// </summary>
    public static InstructionReply? Parse(string json)
    {
        InstructionReply? reply;

        try
        {
            reply = JsonSerializer.Deserialize<InstructionReply>(json, InstructionJson.Options);
        }
        catch (Exception error) when (error is JsonException or NotSupportedException or ArgumentException or InvalidOperationException)
        {
            return null;
        }

        return reply is not null && reply.Conforms() ? reply : null;
    }

    /// <summary>Le meme controle, sur des octets deja bornes (<see cref="InstructionWire"/>).</summary>
    public static InstructionReply? Parse(ReadOnlySpan<byte> utf8)
    {
        try
        {
            return Parse(new UTF8Encoding(false, throwOnInvalidBytes: true).GetString(utf8));
        }
        catch (ArgumentException)
        {
            return null;
        }
    }

    private static readonly Regex Code = new(@"\A[a-z][a-z0-9_]{0,63}\z", RegexOptions.CultureInvariant);
    internal static readonly Regex Identity = new(@"\A[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}\z", RegexOptions.CultureInvariant);
    private static readonly Regex Symbolic = new(@"\A[A-Za-z_][A-Za-z0-9_:(), \-]{0,127}\z", RegexOptions.CultureInvariant);

    private static readonly HashSet<string> JudgeVerdicts = new(StringComparer.Ordinal)
    {
        "off", "approved", "vetoed", "unavailable",
    };

    internal bool Conforms()
    {
        if (Status is not (StatusConstraint or StatusRejected)) return false;
        if (!double.IsFinite(CostUsd) || CostUsd < 0d) return false;
        if (LatencyMs < 0) return false;
        if (Tokens is { } tokens && (tokens.Prompt < 0 || tokens.Completion < 0)) return false;
        if (PolicyId is not null && !Identity.IsMatch(PolicyId)) return false;
        if (Model is not null && Model.Length > 0 && !Identity.IsMatch(Model)) return false;
        if (Judge is not null && !JudgeVerdicts.Contains(Judge)) return false;

        if (Status == StatusRejected)
            return Constraint is null && Reason is not null && Code.IsMatch(Reason);

        if (Constraint is not { } constraint || Reason is not null || Judge == "vetoed") return false;
        if (constraint.Predicate is not null && !Symbolic.IsMatch(constraint.Predicate)) return false;
        if (constraint.ActionClass is not null && !Symbolic.IsMatch(constraint.ActionClass)) return false;
        if (constraint.Factor is { } factor && !float.IsFinite(factor)) return false;

        return constraint.Form switch
        {
            "require_before" or "require_after" => constraint is { Predicate: not null, ActionClass: not null, Factor: null },
            "forbid" => constraint is { Predicate: null, ActionClass: not null, Factor: null },
            "require_always" => constraint is { Predicate: not null, ActionClass: null, Factor: null },
            "penalize" => constraint is { Predicate: null, ActionClass: not null, Factor: not null },
            _ => false,
        };
    }

    public override string ToString()
        => Accepted ? $"{Constraint}" : $"refus ({RefusalLabels.ServiceCode(Reason)})";
}

/// <summary>
/// Ce que le jeu lit de <c>/health</c> : l'identite de la politique de traduction, et rien d'autre.
/// C'est elle qui autorise ou non la reutilisation d'une entree du cache (<see cref="InstructionBroker"/>).
/// </summary>
public static class InstructionHealth
{
    /// <summary>La politique annoncee, ou <c>null</c> si la reponse ne la porte pas sous une forme valide.</summary>
    public static string? PolicyOf(ReadOnlySpan<byte> utf8)
    {
        try
        {
            var reader = new Utf8JsonReader(utf8);
            using var document = JsonDocument.ParseValue(ref reader);

            return !reader.Read()
                   && document.RootElement.ValueKind == JsonValueKind.Object
                   && document.RootElement.TryGetProperty("policy_id", out var policy)
                   && policy.ValueKind == JsonValueKind.String
                   && policy.GetString() is { } value
                   && InstructionReply.Identity.IsMatch(value)
                ? value
                : null;
        }
        catch (Exception error) when (error is JsonException or InvalidOperationException)
        {
            return null;
        }
    }
}
