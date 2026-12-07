namespace Hordinary.AI.Instructions;

/// <summary>Pourquoi une reponse du service n'a pas ete lue jusqu'au bout, ou pas retenue.</summary>
public enum WireFailure
{
    /// <summary>Le service a repondu par un statut HTTP d'erreur autre que la saturation.</summary>
    HttpStatus = 0,

    /// <summary>Code 429 : le service est occupe ou son quota est atteint.</summary>
    Saturated,

    /// <summary>Le corps depassait <c>instructions.max_response_bytes</c> : la lecture a ete coupee.</summary>
    TooLarge,

    /// <summary>Le corps a ete lu, mais il ne respecte pas le contrat.</summary>
    OutOfContract,
}

/// <summary>
/// Une requete qui n'est <b>pas partie</b> : la connexion au service n'a pas pu s'etablir (revue du
/// livrable 18). C'est le seul echec que le courtier relance. Toute autre panne — coupure pendant la
/// lecture, reponse tronquee — survient apres l'envoi : la requete a pu etre traitee, donc facturee,
/// et la renvoyer paierait deux fois.
/// </summary>
public sealed class InstructionNotSentException(Exception? inner = null)
    : Exception("Requete non emise : connexion au service impossible.", inner);

/// <summary>
/// Une reponse que le courtier ne lira pas. Elle porte un code, un statut et une taille, et
/// <b>jamais un extrait du corps</b> : le client journalisait les deux cents premiers caracteres d'une
/// reponse hors contrat, c'est-a-dire du texte choisi par quiconque controlait cette reponse.
/// </summary>
public sealed class InstructionWireException(WireFailure failure, int status, long bytes)
    : Exception($"Reponse du service non retenue ({failure}, statut {status}, {bytes} octets).")
{
    public WireFailure Failure { get; } = failure;

    public int Status { get; } = status;

    /// <summary>Les octets effectivement lus : au plus la limite, plus un octet.</summary>
    public long Bytes { get; } = bytes;

    /// <summary>Le code local du refus, celui que le journal et le libelle affichent.</summary>
    public string Code => Failure switch
    {
        WireFailure.Saturated => RefusalLabels.Saturated,
        WireFailure.TooLarge => RefusalLabels.TooLarge,
        WireFailure.OutOfContract => RefusalLabels.OutOfContract,
        _ => RefusalLabels.HttpError,
    };
}

/// <summary>
/// La lecture d'une reponse HTTP du service, sans HTTP (livrable 18, LLM10).
///
/// <para>
/// C'est une fonction pure sur un <see cref="Stream"/>, et c'est ce qui lui permet de vivre dans le
/// coeur : <c>Hordinary.Core</c> ne reference aucun client HTTP, mais un flux d'octets n'en est pas
/// un. Le client de <c>Scripts/</c> ouvre la reponse en <c>ResponseHeadersRead</c> et passe le flux
/// ici ; il ne lit plus rien lui-meme.
/// </para>
///
/// <para>
/// La limite s'applique <b>pendant</b> la lecture et non apres : <c>ReadAsStringAsync()</c>
/// chargeait tout le corps en memoire avant qu'on puisse en mesurer la taille, si bien qu'une reponse
/// de dix megaoctets — ou une reponse infinie — etait lue en entier pour etre ensuite refusee. Le jeton
/// d'annulation est passe a chaque lecture : une reponse au compte-gouttes s'arrete a l'echeance.
/// </para>
/// </summary>
public static class InstructionWire
{
    private const int Chunk = 8 * 1024;

    /// <summary>Lit au plus <paramref name="maxBytes"/> octets et leve <see cref="WireFailure.TooLarge"/> au-dela.</summary>
    public static async Task<byte[]> ReadBoundedAsync(Stream body, int maxBytes, CancellationToken cancellation)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentOutOfRangeException.ThrowIfNegativeOrZero(maxBytes);

        using var buffer = new MemoryStream(Math.Min(maxBytes, Chunk));
        byte[] chunk = new byte[(int)Math.Min(Chunk, (long)maxBytes + 1)];
        long total = 0;

        while (true)
        {
            cancellation.ThrowIfCancellationRequested();

            int remaining = (int)Math.Min(chunk.Length, maxBytes - total + 1);
            int read = await body.ReadAsync(chunk.AsMemory(0, remaining), cancellation).ConfigureAwait(false);
            if (read == 0) break;

            total += read;

            if (total > maxBytes) throw new InstructionWireException(WireFailure.TooLarge, 200, total);

            buffer.Write(chunk, 0, read);
        }

        return buffer.ToArray();
    }

    /// <summary>
    /// Lit la reponse du service et la rend si elle est au contrat ; leve sinon. Un statut d'erreur
    /// ne fait lire <b>aucun</b> octet du corps : il n'y a rien a en apprendre que le statut ne dise.
    /// </summary>
    public static async Task<InstructionReply> ReadReplyAsync(int status, Stream body, int maxBytes, CancellationToken cancellation)
    {
        if (status == 429) throw new InstructionWireException(WireFailure.Saturated, status, 0);
        if (status is < 200 or > 299) throw new InstructionWireException(WireFailure.HttpStatus, status, 0);

        byte[] bytes = await ReadBoundedAsync(body, maxBytes, cancellation).ConfigureAwait(false);

        return InstructionReply.Parse(bytes) ?? throw new InstructionWireException(WireFailure.OutOfContract, status, bytes.Length);
    }
}
