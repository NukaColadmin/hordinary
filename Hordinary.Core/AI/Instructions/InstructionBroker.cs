using System.Collections.Concurrent;
using System.Text;
using System.Text.Json;
using System.Security.Cryptography;
using Hordinary.AI.Planning.Pddl;

namespace Hordinary.AI.Instructions;

/// <summary>D'ou vient le verdict. Le joueur a le droit de savoir si un modele l'a lu ou non.</summary>
public enum InstructionSource
{
    /// <summary>Le service a traduit la phrase.</summary>
    Service = 0,

    /// <summary>La meme phrase avait deja ete traduite dans cette partie : rien n'est reparti sur le reseau.</summary>
    Cache,

    /// <summary><c>instructions.enabled</c> est a <c>false</c>. Aucune requete n'a ete emise.</summary>
    Disabled,

    /// <summary>Le plafond de depense de la session est atteint.</summary>
    Budget,

    /// <summary>L'echeance de <c>timeout_ms</c>, comptee depuis la soumission, est passee.</summary>
    Timeout,

    /// <summary>Le service est injoignable, sature, ou a repondu autre chose que le contrat.</summary>
    Transport,

    /// <summary>Le service a refuse la phrase lui-meme (noeud <c>project</c>).</summary>
    ServiceRefusal,

    /// <summary>Le service a rendu une contrainte que le portillon 1 refuse.</summary>
    Grammar,
}

/// <summary>Le verdict d'une traduction, avant que le joueur et les portillons 2 et 4 n'aient leur mot a dire.</summary>
/// <param name="Constraint">La contrainte dans la grammaire fermee, quand il y en a une.</param>
/// <param name="Reason">Ce qui est montre au joueur : toujours un libelle local (<see cref="RefusalLabels"/>).</param>
/// <param name="Fallback">Vrai si le joueur doit se rabattre sur les instructions pre-ecrites.</param>
public sealed record InstructionOutcome(
    bool Accepted,
    string? Constraint,
    string Reason,
    InstructionSource Source,
    bool Fallback,
    InstructionReply? Reply = null)
{
    /// <summary>Le code du verdict : famille de refus du service, ou code constate par le jeu.</summary>
    public string Code { get; init; } = string.Empty;

    /// <summary>L'identifiant de correlation, le meme que dans les journaux du jeu et du service.</summary>
    public string? RequestId { get; init; }

    /// <summary>Du declenchement de la traduction au verdict, en millisecondes.</summary>
    public long ElapsedMs { get; init; }

    public override string ToString() => Accepted ? $"{Constraint} ({Source})" : $"{Code} ({Source})";
}

/// <summary>
/// Ce que le service sait faire, vu du coeur : une requete entre, une reponse au contrat sort.
///
/// <para>
/// C'est un delegue et non une interface a implementer, et c'est ce qui permet a
/// <see cref="InstructionBroker"/> de vivre dans <c>Hordinary.Core</c> : le transport est HTTP dans
/// le jeu, une reponse en dur dans les tests, et le coeur ne connait ni l'un ni l'autre. L'invariant
/// « <c>Hordinary.Core</c> ne reference aucun client HTTP » n'est donc pas une discipline mais une
/// consequence — il n'y a pas d'endroit ou en mettre un.
/// </para>
///
/// <para>
/// Une reponse que le transport n'a pas pu retenir se signale par <see cref="InstructionWireException"/>
/// (trop grande, saturee, hors contrat), jamais par un extrait de son corps.
/// </para>
/// </summary>
public delegate Task<InstructionReply?> InstructionTransport(InstructionRequest request, CancellationToken cancellation);

/// <summary>
/// L'identite de la politique de traduction que le service applique maintenant (<c>/health</c>), ou
/// <c>null</c> si on ne la connait pas. Locale et gratuite : elle ne declenche aucun appel facture.
/// </summary>
public delegate Task<string?> PolicyProbe(CancellationToken cancellation);

/// <summary>
/// Tout ce qu'il y a a decider autour d'un appel au service de langage, et rien de ce qu'il faut pour
/// l'emettre (livrables 15 et 18).
///
/// <para>
/// La repartition est le point de la classe. Le cache, le plafond de depense, l'echeance, la reprise,
/// le portillon 1 sur la reponse, les libelles de refus et le repli sur les instructions pre-ecrites
/// sont des <b>decisions</b>, donc testables sans reseau et testees comme telles. Le HTTP est un
/// <b>transport</b>, donc dans <c>Scripts/</c>, ou il tient en quelques lignes qu'aucune logique
/// n'habite.
/// </para>
///
/// <para>
/// <b>L'echeance court depuis la soumission</b> (livrable 18). Elle courait par tentative, avec une
/// reprise : seize secondes au pire, et une seconde requete facturee partie apres l'expiration de la
/// premiere. Elle est desormais unique, transmise au service (<c>deadline_ms</c>), et une reponse
/// arrivee apres elle est ignoree — son cout, lui, est compte : la reponse n'est plus attendue, mais
/// elle a ete payee.
/// </para>
///
/// <para>
/// Le determinisme du jeu ne vient jamais du modele. Il vient de deux choses : ce cache, dont la cle
/// est <c>(phrase normalisee, graine, empreinte du contexte, politique de traduction)</c>, et le fait
/// qu'une contrainte acceptee est figee dans la mission. Une entree du cache n'est reutilisee que si
/// la politique courante du service est <b>connue</b> et identique a celle qui l'a produite : une
/// traduction faite sans juge n'est pas resservie sous une politique qui en a un.
/// </para>
/// </summary>
public sealed class InstructionBroker
{
    private readonly ConcurrentDictionary<string, InstructionOutcome> _cache = new(StringComparer.Ordinal);
    private readonly InstructionTransport _transport;
    private readonly PolicyProbe? _probe;
    private readonly TimeProvider _time;
    private readonly object _budgetLock = new();
    private double _spent;
    private int _calls;

    /// <param name="probe">
    /// Ce qui dit la politique courante du service avant toute reutilisation du cache. Absent, le
    /// courtier s'en tient a la derniere politique qu'une reponse lui a apprise.
    /// </param>
    /// <param name="time">L'horloge de l'echeance ; injectable pour que les tests la commandent.</param>
    public InstructionBroker(InstructionSettings settings, InstructionTransport transport, PolicyProbe? probe = null, TimeProvider? time = null)
    {
        Settings = settings ?? throw new ArgumentNullException(nameof(settings));
        Settings.Validate();
        _transport = transport ?? throw new ArgumentNullException(nameof(transport));
        _probe = probe;
        _time = time ?? TimeProvider.System;
    }

    public InstructionSettings Settings { get; }

    /// <summary>Ce que la session a deja coute, en dollars, tel que le fournisseur le rapporte.</summary>
    public double Spent
    {
        get { lock (_budgetLock) return _spent; }
    }

    /// <summary>Nombre de requetes reellement emises. Un test s'en sert pour prouver qu'il n'y en a eu aucune.</summary>
    public int Calls => Volatile.Read(ref _calls);

    /// <summary>La derniere politique de traduction connue du service, ou <c>null</c>.</summary>
    public string? KnownPolicy { get; private set; }

    /// <summary>Vrai si une requete est encore possible : service actif et plafond non atteint.</summary>
    public bool Available => Settings.Enabled && Spent < Settings.OpenRouter.MaxCostUsdPerSession;

    /// <summary>
    /// Les lignes de journal, deja formatees par <see cref="InstructionJournal"/> : identifiant, code,
    /// taille, duree. Jamais la phrase, jamais un texte du modele.
    /// </summary>
    public event Action<string>? Journal;

    /// <summary>
    /// Traduit une phrase de joueur en contrainte de la grammaire fermee.
    ///
    /// <para>
    /// La methode ne leve jamais : un service absent, lent ou bavard est un cas de fonctionnement
    /// normal, pas une exception. Ce qui en sort est toujours un verdict affichable, et
    /// <see cref="InstructionOutcome.Fallback"/> dit si le joueur doit se rabattre sur les
    /// instructions pre-ecrites.
    /// </para>
    /// </summary>
    public async Task<InstructionOutcome> TranslateAsync(
        string? utterance,
        int seed,
        PddlDomain domain,
        IEnumerable<TacticalConstraint>? active = null,
        CancellationToken cancellation = default)
    {
        ArgumentNullException.ThrowIfNull(domain);

        long started = _time.GetTimestamp();
        string requestId = InstructionJournal.NewRequestId();
        string phrase = Normalize(utterance, Settings.MaxChars);

        InstructionOutcome Done(InstructionOutcome outcome)
        {
            var stamped = outcome with { RequestId = requestId, ElapsedMs = Elapsed(started) };
            Journal?.Invoke(InstructionJournal.Line(requestId, "verdict", stamped.Code, durationMs: stamped.ElapsedMs));
            return stamped;
        }

        if (phrase.Length == 0)
            return Done(Refusal(RefusalLabels.Empty, InstructionSource.Grammar, fallback: false));

        if (!Settings.Enabled)
            return Done(Refusal(RefusalLabels.Disabled, InstructionSource.Disabled, fallback: true));

        var vocabulary = DomainDigest.From(domain);
        var context = InstructionContext.Of(active);
        string contextHash = ContextHash(vocabulary.VocabularyHash, context);

        string? policy = Settings.CacheEnabled
            ? await PolicyAsync(started, cancellation).ConfigureAwait(false)
            : null;

        if (cancellation.IsCancellationRequested)
            return Done(Refusal(RefusalLabels.Cancelled, InstructionSource.Transport, fallback: true));

        if (Remaining(started) <= 0)
            return Done(Refusal(RefusalLabels.Timeout, InstructionSource.Timeout, fallback: true));

        if (policy is not null && _cache.TryGetValue(CacheKey(phrase, seed, contextHash, policy), out var cached))
            return Done(cached with { Source = InstructionSource.Cache });

        var outcome = await AskAsync(requestId, phrase, seed, vocabulary, context, domain, started, cancellation).ConfigureAwait(false);

        if (Settings.CacheEnabled && Cacheable(outcome))
            _cache[CacheKey(phrase, seed, contextHash, outcome.Reply!.PolicyId!)] = outcome;

        return Done(outcome);
    }

    /// <summary>
    /// Ce qui se garde : une proposition, un refus qui tient a la phrase, une sortie hors grammaire —
    /// toujours sous la politique qui les a produits. Ne se gardent jamais une panne (le service peut
    /// etre en train de demarrer), un refus operationnel (plafond, echeance, version), une reponse sans
    /// politique, ni une reponse rendue juge indisponible.
    /// </summary>
    private static bool Cacheable(InstructionOutcome outcome)
        => outcome.Reply is { PolicyId: not null } reply
           && reply.Judge is "off" or "approved" or "vetoed"
           && outcome.Source is InstructionSource.Service or InstructionSource.ServiceRefusal or InstructionSource.Grammar
           && (outcome.Source != InstructionSource.ServiceRefusal || !RefusalLabels.IsOperational(outcome.Code));

    private async Task<string?> PolicyAsync(long started, CancellationToken cancellation)
    {
        if (_probe is null) return KnownPolicy;

        long remaining = Remaining(started);
        if (remaining <= 0) return null;

        try
        {
            using var timeout = new CancellationTokenSource(TimeSpan.FromMilliseconds(Math.Min(remaining, 1000)), _time);
            using var limit = CancellationTokenSource.CreateLinkedTokenSource(cancellation, timeout.Token);

            string? policy = await _probe(limit.Token).WaitAsync(limit.Token).ConfigureAwait(false);
            KnownPolicy = policy;
            return KnownPolicy;
        }
        catch (Exception)
        {
            // Inconnue : le cache n'est pas reutilise, et c'est le service qui tranchera.
            KnownPolicy = null;
            return null;
        }
    }

    private async Task<InstructionOutcome> AskAsync(
        string requestId,
        string phrase,
        int seed,
        DomainDigest vocabulary,
        InstructionContext context,
        PddlDomain domain,
        long started,
        CancellationToken cancellation)
    {
        InstructionOutcome? last = null;

        for (int attempt = 0; attempt <= Math.Max(0, Settings.Retries); attempt++)
        {
            long remaining = Remaining(started);

            // Aucune requete n'est entamee apres l'echeance, reprise comprise.
            if (cancellation.IsCancellationRequested) return Refusal(RefusalLabels.Cancelled, InstructionSource.Transport, fallback: true);
            if (remaining <= 0) return Refusal(RefusalLabels.Timeout, InstructionSource.Timeout, fallback: true);
            if (!Available) return Refusal(RefusalLabels.Budget, InstructionSource.Budget, fallback: true);

            var request = new InstructionRequest(
                InstructionContract.Version,
                requestId,
                vocabulary.VocabularyHash,
                phrase,
                seed,
                Settings.MaxChars,
                (int)Math.Min(int.MaxValue, remaining),
                context,
                _time.GetUtcNow().ToUnixTimeMilliseconds() + remaining);

            using var timeout = new CancellationTokenSource(TimeSpan.FromMilliseconds(remaining), _time);
            using var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancellation, timeout.Token);

            InstructionReply? reply;

            try
            {
                deadline.Token.ThrowIfCancellationRequested();
                Interlocked.Increment(ref _calls);
                reply = await ReceiveAndAccountAsync(request, deadline.Token).WaitAsync(deadline.Token).ConfigureAwait(false);
            }
            catch (OperationCanceledException)
            {
                // L'echeance est passee : on ne relance pas. La requete a pu etre traitee, donc
                // facturee ; la renvoyer paierait deux fois une reponse que personne n'attend plus.
                return cancellation.IsCancellationRequested
                    ? Refusal(RefusalLabels.Cancelled, InstructionSource.Transport, fallback: true)
                    : Refusal(RefusalLabels.Timeout, InstructionSource.Timeout, fallback: true);
            }
            catch (InstructionWireException error)
            {
                Journal?.Invoke(InstructionJournal.Line(requestId, "reponse_non_retenue", error.Code, error.Bytes, Elapsed(started)));
                return Refusal(error.Code, InstructionSource.Transport, fallback: true);
            }
            catch (InstructionNotSentException)
            {
                // La requete n'est pas partie : une reprise est permise, dans le temps qui reste.
                last = Refusal(RefusalLabels.Transport, InstructionSource.Transport, fallback: true);
                continue;
            }
            catch (Exception)
            {
                // Partie, ou peut-etre partie : une coupure pendant la lecture survient apres le
                // traitement. Relancer enverrait un second POST pour une reponse deja payee.
                return Refusal(RefusalLabels.Transport, InstructionSource.Transport, fallback: true);
            }

            if (cancellation.IsCancellationRequested)
                return Refusal(RefusalLabels.Cancelled, InstructionSource.Transport, fallback: true);

            if (timeout.IsCancellationRequested || Remaining(started) <= 0)
            {
                // Arrivee apres l'echeance : le repli est deja a l'ecran, la reponse est ignoree.
                Journal?.Invoke(InstructionJournal.Line(requestId, "reponse_tardive_ignoree", RefusalLabels.Timeout, durationMs: Elapsed(started)));
                return Refusal(RefusalLabels.Timeout, InstructionSource.Timeout, fallback: true);
            }

            if (reply is null) return Refusal(RefusalLabels.OutOfContract, InstructionSource.Transport, fallback: true);

            KnownPolicy = reply.PolicyId;

            return Project(reply, domain);
        }

        return Remaining(started) <= 0
            ? Refusal(RefusalLabels.Timeout, InstructionSource.Timeout, fallback: true)
            : last ?? Refusal(RefusalLabels.Transport, InstructionSource.Transport, fallback: true);
    }

    private async Task<InstructionReply?> ReceiveAndAccountAsync(InstructionRequest request, CancellationToken cancellation)
    {
        var reply = await _transport(request, cancellation).ConfigureAwait(false);
        if (reply is null || !reply.Conforms()) return null;

        // Le cout est compte si la reponse arrive meme apres le verdict visible.
        lock (_budgetLock) _spent += reply.CostUsd;

        return reply;
    }

    private static InstructionOutcome Refusal(string code, InstructionSource source, bool fallback, InstructionReply? reply = null)
        => new(false, null, RefusalLabels.For(code), source, fallback, reply) { Code = code };

    /// <summary>
    /// Le portillon 1 sur la sortie du service. C'est <b>la meme ligne de code</b> qui refuse une
    /// contrainte tapee a la main dans le panneau : rien n'est verifie parce qu'on se mefie des
    /// modeles, tout est verifie parce que c'est une contrainte.
    ///
    /// <para>
    /// Le refus affiche ne recopie rien de la sortie du modele — ni son message, ni les symboles
    /// qu'il a inventes. Le libelle est celui du code.
    /// </para>
    /// </summary>
    private InstructionOutcome Project(InstructionReply reply, PddlDomain domain)
    {
        if (!reply.Accepted)
        {
            string code = RefusalLabels.ServiceCode(reply.Reason);
            return Refusal(code, InstructionSource.ServiceRefusal, RefusalLabels.IsOperational(code), reply with { Reason = code });
        }

        string? text = reply.Constraint!.ToGrammar();
        if (text is null) return Refusal(RefusalLabels.Grammar, InstructionSource.Grammar, fallback: true, reply);

        var grammar = ConstraintGrammar.Parse(text, domain, Settings);

        return grammar.Accepted
            ? new InstructionOutcome(true, grammar.Constraint!.Text, grammar.Constraint.Text, InstructionSource.Service, false, reply) { Code = "proposition" }
            : Refusal(RefusalLabels.Grammar, InstructionSource.Grammar, fallback: true, reply);
    }

    private long Remaining(long started) => Settings.TimeoutMs - Elapsed(started);

    private long Elapsed(long started) => (long)_time.GetElapsedTime(started).TotalMilliseconds;

    /// <summary>
    /// La cle du cache. Les quatre termes sont necessaires : la phrase parce que c'est elle qu'on
    /// traduit, la graine parce que le vocabulaire nommable depend de la carte tiree, l'empreinte du
    /// contexte parce que le vocabulaire et les contraintes actives peuvent changer la traduction, et la
    /// politique parce qu'un autre prompt, un autre modele ou un juge en plus ne rendent pas la meme
    /// proposition.
    /// </summary>
    public static string CacheKey(string phrase, int seed, string contextHash, string policy)
        => string.Join('\u001f', phrase, seed.ToString(System.Globalization.CultureInfo.InvariantCulture), contextHash, policy);

    /// <summary>Empreinte du contexte complet pour le cache ; aucune preuve d'origine.</summary>
    public static string ContextHash(string vocabularyHash, InstructionContext context)
    {
        ArgumentNullException.ThrowIfNull(context);

        var canonical = new
        {
            vocabulary_hash = vocabularyHash,
            objects = context.Objects.OrderBy(entry => entry.Name, StringComparer.Ordinal).ThenBy(entry => entry.Type, StringComparer.Ordinal).ToList(),
            active_constraints = context.ActiveConstraints.Order(StringComparer.Ordinal).ToList(),
        };

        return Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(JsonSerializer.Serialize(canonical, InstructionJson.Options))));
    }

    /// <summary>
    /// Nettoie la phrase : espaces reduits, casse effacee, coupe au-dela de <c>max_chars</c>.
    ///
    /// <para>
    /// La normalisation sert le cache avant tout — « Regroupez-vous  avant d'entrer » et
    /// « regroupez-vous avant d'entrer » sont la meme demande et ne doivent pas etre payees deux
    /// fois. Le service normalise de son cote aussi (noeud <c>normalize</c>) ; les deux sont
    /// volontairement redondants, parce que le cache est ici et que la troncature doit etre la avant
    /// que les jetons ne partent.
    /// </para>
    /// </summary>
    public static string Normalize(string? utterance, int maxChars)
    {
        if (string.IsNullOrWhiteSpace(utterance)) return string.Empty;

        var builder = new StringBuilder(utterance.Length);
        bool space = false;

        foreach (char character in utterance.Trim())
        {
            if (char.IsWhiteSpace(character))
            {
                space = true;
                continue;
            }

            if (space && builder.Length > 0) builder.Append(' ');

            space = false;
            builder.Append(char.ToLowerInvariant(character));
        }

        string phrase = builder.ToString();

        return maxChars > 0 && phrase.Length > maxChars ? phrase[..maxChars] : phrase;
    }
}
