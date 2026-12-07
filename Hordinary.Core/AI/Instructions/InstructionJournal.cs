using System.Globalization;
using System.Text;

namespace Hordinary.AI.Instructions;

/// <summary>
/// Le format d'une ligne de journal d'instruction (livrable 18, LLM02 et LLM10).
///
/// <para>
/// Une ligne ne porte que <b>un identifiant de requete, un evenement, un code, une taille et une
/// duree</b>. Ni la phrase du joueur, ni un texte du modele, ni un en-tete : les journaux usuels
/// partent dans des rapports de bogue, des captures et des depots, et la consigne d'un joueur n'a rien
/// a y faire. Le format vit dans le coeur pour etre teste ; <c>Trace</c> ne fait que l'imprimer.
/// </para>
///
/// <para>
/// Chaque champ est neutralise (<see cref="Neutralize"/>) meme quand il vient du jeu : un code
/// inconnu peut venir d'une reponse du service, et un caractere de controle dans une console peut
/// effacer la ligne precedente ou en simuler une autre.
/// </para>
/// </summary>
public static class InstructionJournal
{
    /// <summary>Le canal des lignes, au sens de <c>Trace</c> : le crochet initial est son nom.</summary>
    public const string Channel = "[Instruction]";

    public static string Line(string? requestId, string @event, string? code = null, long? bytes = null, long? durationMs = null)
    {
        var line = new StringBuilder(Channel);

        line.Append(" requete=").Append(Neutralize(requestId ?? "-", 32));
        line.Append(" evenement=").Append(Neutralize(@event, 32));
        if (code is not null) line.Append(" code=").Append(Neutralize(code, 64));
        if (bytes is not null) line.Append(" octets=").Append(bytes.Value.ToString(CultureInfo.InvariantCulture));
        if (durationMs is not null) line.Append(" duree_ms=").Append(durationMs.Value.ToString(CultureInfo.InvariantCulture));

        return line.ToString();
    }

    /// <summary>
    /// Remplace tout caractere de controle — saut de ligne, echappement ANSI, retour chariot, caracteres
    /// de mise en forme invisibles — par <c>?</c>, et coupe a <paramref name="max"/> caracteres.
    /// </summary>
    public static string Neutralize(string? text, int max = 256)
    {
        if (string.IsNullOrEmpty(text)) return string.Empty;

        var builder = new StringBuilder(Math.Min(text.Length, max));

        foreach (char character in text)
        {
            if (builder.Length >= max) break;

            var category = char.GetUnicodeCategory(character);
            bool unsafeCharacter = char.IsControl(character)
                                   || category is UnicodeCategory.Format or UnicodeCategory.LineSeparator or UnicodeCategory.ParagraphSeparator
                                   || char.IsSurrogate(character);

            builder.Append(unsafeCharacter ? '?' : character);
        }

        return builder.ToString();
    }

    /// <summary>Un identifiant de requete : huit octets aleatoires en hexadecimal, rien de la phrase.</summary>
    public static string NewRequestId()
        => Convert.ToHexString(System.Security.Cryptography.RandomNumberGenerator.GetBytes(8)).ToLowerInvariant();
}
