using System;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Hordinary.AI.Instructions;
using Hordinary.AI.Planning.Pddl;
using Hordinary.Game;

namespace Hordinary.Instructions;

/// <summary>
/// Le client du service de langage (livrables 15 et 18). Il ne decide de rien : il poste, il passe le
/// flux de la reponse au coeur, il rend.
///
/// <para>
/// Toute la logique — cache, plafond de depense, echeance, reprise, portillon 1 sur la reponse, repli
/// sur les instructions pre-ecrites — est dans <see cref="InstructionBroker"/>, cote
/// <c>Hordinary.Core</c>, ou elle se teste sans reseau. La lecture elle-meme y est aussi
/// (<see cref="InstructionWire"/>) : la reponse est ouverte en <c>ResponseHeadersRead</c> et lue par
/// morceaux, bornee a <c>instructions.max_response_bytes</c> et annulee a l'echeance. Elle etait lue
/// en entier par <c>ReadAsStringAsync()</c>, sans limite ni jeton d'annulation, et un extrait de deux
/// cents caracteres d'une reponse hors contrat partait au journal.
/// </para>
///
/// <para>
/// Le jeu ne connait ni cle d'API ni fournisseur. Il parle au service FastAPI de <c>service/</c>, sur
/// <c>instructions.endpoint</c>, qui parle a OpenRouter a sa place. C'est ce qui permet a la cle de
/// vivre dans une variable d'environnement du service et de n'entrer ni dans le depot, ni dans le
/// binaire du jeu, ni dans la memoire du processus Godot.
/// </para>
/// </summary>
public sealed class InstructionClient : IDisposable
{
    /// <summary>Une reponse de <c>/health</c> tient en quelques centaines d'octets.</summary>
    private const int HealthBytes = 4096;

    private readonly HttpClient _http;
    private readonly InstructionSettings _settings;
    private readonly Uri _endpoint;
    private readonly bool _owned;

    /// <param name="http">
    /// Injectable pour que le transport soit remplacable — par un faux dans un banc d'essai, par un
    /// client partage dans le jeu. Null : le client en cree un et le fermera.
    /// </param>
    public InstructionClient(InstructionSettings settings, HttpClient? http = null)
    {
        _settings = settings ?? throw new ArgumentNullException(nameof(settings));
        Broker = new InstructionBroker(_settings, PostAsync, ProbeAsync);
        _endpoint = new Uri(_settings.Endpoint);
        _owned = http is null;

        // Le delai est tenu par le courtier, jeton d'annulation a l'appui : un Timeout de HttpClient
        // leve une TaskCanceledException que rien ne distingue d'une annulation du joueur.
        _http = http ?? new HttpClient(new SocketsHttpHandler
        {
            AllowAutoRedirect = false,
            MaxResponseDrainSize = 0,
        }) { Timeout = Timeout.InfiniteTimeSpan };

        // Le format est celui du coeur (InstructionJournal) : identifiant, code, taille, duree.
        Broker.Journal += line => Trace.Print(line);
    }

    /// <summary>Le courtier, pour lire ce que la session a depense et si une requete reste possible.</summary>
    public InstructionBroker Broker { get; }

    /// <summary>
    /// Traduit une phrase du joueur. Ne leve jamais : un service absent est un cas de fonctionnement
    /// normal, et ce qui revient est toujours un verdict affichable.
    /// </summary>
    public Task<InstructionOutcome> TranslateAsync(
        string? text,
        int seed,
        PddlDomain domain,
        System.Collections.Generic.IEnumerable<TacticalConstraint>? active = null,
        CancellationToken cancellation = default)
        => Broker.TranslateAsync(text, seed, domain, active, cancellation);

    private async Task<InstructionReply?> PostAsync(InstructionRequest request, CancellationToken cancellation)
    {
        using var content = new StringContent(request.ToJson(), Encoding.UTF8, "application/json");
        using var message = new HttpRequestMessage(HttpMethod.Post, _endpoint) { Content = content };

        string? token = Environment.GetEnvironmentVariable("HORDINARY_SERVICE_TOKEN");
        if (!string.IsNullOrEmpty(token))
            message.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);

        using var response = await SendAsync(message, cancellation).ConfigureAwait(false);
        await using var body = await response.Content.ReadAsStreamAsync(cancellation).ConfigureAwait(false);

        return await InstructionWire.ReadReplyAsync((int)response.StatusCode, body, _settings.MaxResponseBytes, cancellation).ConfigureAwait(false);
    }

    /// <summary>
    /// Envoie, et distingue l'echec qui laisse la requete a quai — connexion impossible, nom introuvable
    /// — de celui qui survient une fois qu'elle est partie. Seul le premier autorise une reprise
    /// (<see cref="InstructionNotSentException"/>).
    /// </summary>
    private async Task<HttpResponseMessage> SendAsync(HttpRequestMessage message, CancellationToken cancellation)
    {
        try
        {
            return await _http.SendAsync(message, HttpCompletionOption.ResponseHeadersRead, cancellation).ConfigureAwait(false);
        }
        catch (HttpRequestException error) when (
            !cancellation.IsCancellationRequested
            && error.HttpRequestError is HttpRequestError.ConnectionError or HttpRequestError.NameResolutionError)
        {
            throw new InstructionNotSentException(error);
        }
    }

    /// <summary>La politique de traduction courante, lue sur <c>/health</c> : locale, gratuite, bornee.</summary>
    private async Task<string?> ProbeAsync(CancellationToken cancellation)
    {
        using var response = await _http.GetAsync(new Uri(_endpoint, "/health"), HttpCompletionOption.ResponseHeadersRead, cancellation).ConfigureAwait(false);
        if (!response.IsSuccessStatusCode) return null;

        await using var body = await response.Content.ReadAsStreamAsync(cancellation).ConfigureAwait(false);
        byte[] bytes = await InstructionWire.ReadBoundedAsync(body, HealthBytes, cancellation).ConfigureAwait(false);

        return InstructionHealth.PolicyOf(bytes);
    }

    public void Dispose()
    {
        if (_owned) _http.Dispose();
    }
}
