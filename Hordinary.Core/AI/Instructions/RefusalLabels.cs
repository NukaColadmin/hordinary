namespace Hordinary.AI.Instructions;

/// <summary>
/// Ce que le joueur lit quand une phrase n'est pas devenue une proposition (livrable 18, LLM10).
///
/// <para>
/// Les libelles sont <b>locaux</b> : chaque code de refus a sa phrase, ecrite ici, et un code inconnu
/// prend le libelle generique. Le jeu affichait le <c>message</c> redige par le modele ; une phrase
/// de joueur pouvait donc faire ecrire a l'ecran n'importe quoi au nom du jeu — un faux bilan, une
/// fausse consigne, une adresse ou « recuperer sa cle ». Le modele choisit desormais au plus une
/// famille dans une liste fermee, et le jeu choisit les mots.
/// </para>
///
/// <para>
/// Les codes du service sont le miroir de <c>RefusalFamily</c> dans <c>service/app/contracts.py</c> ;
/// les codes locaux (<see cref="Timeout"/>, <see cref="TooLarge"/>…) disent ce que le jeu a constate
/// lui-meme sur le transport.
/// </para>
/// </summary>
public static class RefusalLabels
{
    // --- Codes rendus par le service --------------------------------------------------------------

    public const string Preference = "preference_not_constraint";
    public const string OutOfScope = "out_of_scope";
    public const string NotExpressible = "not_expressible";
    public const string UnknownSymbol = "unknown_symbol";
    public const string Conditional = "conditional_not_supported";
    public const string Empty = "empty_utterance";
    public const string ProviderUnavailable = "provider_unavailable";
    public const string BudgetExhausted = "budget_exhausted";
    public const string DeadlineExceeded = "deadline_exceeded";
    public const string IncompatibleContract = "incompatible_contract";
    public const string InvalidContext = "invalid_context";
    public const string JudgeVeto = "judge_veto";
    public const string UnknownRefusal = "unknown_refusal";

    // --- Codes constates par le jeu ---------------------------------------------------------------

    public const string Disabled = "disabled";
    public const string Budget = "client_budget";
    public const string Timeout = "timeout";
    public const string Cancelled = "cancelled";
    public const string Transport = "transport";
    public const string Saturated = "saturated";
    public const string TooLarge = "too_large";
    public const string OutOfContract = "out_of_contract";
    public const string HttpError = "http_error";
    public const string Grammar = "grammar";

    /// <summary>Le libelle d'un code que cette table ne connait pas.</summary>
    public const string Generic = "La consigne n'a pas pu etre traduite. Les instructions pre-ecrites restent disponibles.";

    private static readonly IReadOnlyDictionary<string, string> Labels = new Dictionary<string, string>(StringComparer.Ordinal)
    {
        [Preference] = "Cette consigne exprime une intention generale sans nommer d'action du jeu : elle ne devient pas une regle de plan.",
        [OutOfScope] = "Cette phrase ne porte pas sur la mission.",
        [NotExpressible] = "Cette consigne porte sur la mission, mais aucune des cinq formes de regle ne l'ecrit.",
        [UnknownSymbol] = "Cette consigne nomme un geste, un objet ou un lieu que le jeu ne connait pas.",
        [Conditional] = "Une consigne qui depend de ce qu'on trouvera sur place ne s'ecrit pas comme une regle de plan.",
        [Empty] = "Consigne vide.",
        [ProviderUnavailable] = "Le service de langage n'a pas pu joindre de modele.",
        [BudgetExhausted] = "Le plafond de depense du service est atteint.",
        [DeadlineExceeded] = "Le service n'a pas eu le temps de traduire la consigne.",
        [IncompatibleContract] = "Le service et le jeu ne partagent pas la meme version du vocabulaire : traduction refusee.",
        [InvalidContext] = "Le contexte de partie envoye au service a ete refuse.",
        [JudgeVeto] = "Le controle de fidelite a juge que la traduction trahissait la consigne.",
        [Disabled] = "Service de langage coupe (instructions.enabled). Les instructions pre-ecrites portent les memes contraintes.",
        [Budget] = "Plafond de depense de la session atteint.",
        [Timeout] = "Le service n'a pas repondu a temps.",
        [Cancelled] = "Traduction annulee.",
        [Transport] = "Service de langage injoignable.",
        [Saturated] = "Le service est occupe ou sature.",
        [TooLarge] = "La reponse du service depassait la taille autorisee : lecture coupee.",
        [OutOfContract] = "La reponse du service ne respecte pas le contrat : ignoree.",
        [HttpError] = "Le service a repondu par une erreur.",
        [Grammar] = "La traduction proposee sort de la grammaire fermee : refusee par le portillon 1.",
    };

    /// <summary>Les codes connus, pour les tests et la documentation.</summary>
    public static IEnumerable<string> Codes => Labels.Keys;

    /// <summary>Le libelle local d'un code ; le libelle generique pour un code inconnu ou absent.</summary>
    public static string For(string? code)
        => code is not null && Labels.TryGetValue(code, out string? label) ? label : Generic;

    /// <summary>Seuls les codes publics du service atteignent le verdict et les journaux du jeu.</summary>
    internal static string ServiceCode(string? code) => code is
        Preference or OutOfScope or NotExpressible or UnknownSymbol or Conditional or Empty
        or ProviderUnavailable or BudgetExhausted or DeadlineExceeded or IncompatibleContract or InvalidContext or JudgeVeto
            ? code : UnknownRefusal;

    /// <summary>Vrai si le code dit une panne et non un verdict sur la phrase : le joueur doit se replier.</summary>
    public static bool IsOperational(string? code) => code is
        ProviderUnavailable or BudgetExhausted or DeadlineExceeded or IncompatibleContract or InvalidContext
        or Disabled or Budget or Timeout or Transport or Saturated or TooLarge or OutOfContract or HttpError or Grammar;
}
