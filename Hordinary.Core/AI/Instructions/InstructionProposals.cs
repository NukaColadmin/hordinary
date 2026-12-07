namespace Hordinary.AI.Instructions;

/// <summary>Ou en est la phrase libre du joueur.</summary>
public enum ProposalState
{
    /// <summary>Rien en cours.</summary>
    Idle = 0,

    /// <summary>Une traduction est demandee ; sa reponse n'est pas encore arrivee.</summary>
    Waiting,

    /// <summary>Une proposition est a l'ecran : le joueur peut l'appliquer ou l'annuler.</summary>
    Proposed,

    /// <summary>La derniere proposition a ete appliquee.</summary>
    Applied,

    /// <summary>Le joueur a annule la derniere proposition. Rien n'a change.</summary>
    Cancelled,

    /// <summary>La phrase ou le contexte ont change : la proposition, ou l'attente, ne vaut plus rien.</summary>
    Invalidated,

    /// <summary>La traduction a ete refusee, ou l'application a echoue a un portillon.</summary>
    Refused,
}

/// <summary>
/// Une soumission. Le numero suffit a reconnaitre une reponse perimee ; la phrase et l'empreinte du
/// contexte disent ce que la proposition supposait au moment ou elle a ete demandee.
/// </summary>
public sealed record InstructionTicket(int Number, string Utterance, int Seed, string Context);

/// <summary>Ce que le joueur lit avant de decider : sa phrase, la contrainte, et ce qu'elle veut dire.</summary>
public sealed record InstructionProposal(
    InstructionTicket Ticket,
    string Utterance,
    string Constraint,
    string Paraphrase,
    InstructionSource Source);

/// <summary>
/// Une traduction devient une <b>proposition</b>, jamais une contrainte active (livrable 18, LLM01,
/// LLM03, LLM07).
///
/// <para>
/// Le panneau ajoutait la contrainte des le retour du service, cache compris. Une phrase trompeuse —
/// ou une traduction juste en apparence et fausse sur le fond — changeait donc le domaine de
/// planification sans que personne l'ait lue. Elle s'affiche desormais avec sa reformulation
/// deterministe (<see cref="ConstraintParaphrase"/>), et seul <see cref="Apply"/> l'ajoute.
/// </para>
///
/// <para>
/// La machine a etats vit dans le coeur pour etre testee sans moteur ; le panneau ne fait que cabler
/// <b>Appliquer</b> et <b>Annuler</b>. Trois regles la tiennent :
/// </para>
/// <list type="bullet">
/// <item>chaque soumission recoit un ticket, et une reponse dont le ticket n'est plus le ticket
/// courant est ignoree — y compris celle qui arrive apres qu'on a modifie la phrase ;</item>
/// <item>modifier la phrase, annuler, ajouter ou retirer une autre contrainte, changer de graine
/// invalide la proposition ;</item>
/// <item><see cref="Apply"/> revalide dans le contexte <b>courant</b> (portillons 1 et 2) puis ajoute
/// une seule fois.</item>
/// </list>
///
/// <para>
/// Les instructions pre-ecrites et la grammaire fermee tapee a la main, service coupe, ne passent pas
/// par une proposition (<see cref="AddDirect"/>) : le joueur a choisi lui-meme le texte exact qui
/// s'applique, il n'y a rien a lui faire relire.
/// </para>
/// </summary>
public sealed class InstructionProposals(TacticalInstructions instructions)
{
    private readonly TacticalInstructions _instructions = instructions ?? throw new ArgumentNullException(nameof(instructions));
    private int _issued;

    public TacticalInstructions Instructions => _instructions;

    public ProposalState State { get; private set; } = ProposalState.Idle;

    /// <summary>La soumission dont on attend la reponse, ou <c>null</c>.</summary>
    public InstructionTicket? Pending { get; private set; }

    /// <summary>La proposition a l'ecran, ou <c>null</c>.</summary>
    public InstructionProposal? Current { get; private set; }

    /// <summary>Le dernier refus ou la derniere invalidation, en libelle local.</summary>
    public string? LastReason { get; private set; }

    /// <summary>
    /// L'empreinte du contexte dans lequel une proposition vaut : la graine et les contraintes
    /// actives. Le domaine en decoule — il est recompile depuis la source a chaque changement.
    /// </summary>
    public string Context(int seed)
        => seed.ToString(System.Globalization.CultureInfo.InvariantCulture) + "|"
           + string.Join("|", _instructions.Active.Select(constraint => constraint.Text).Order(StringComparer.Ordinal));

    /// <summary>Une nouvelle phrase part en traduction. Toute proposition ou attente precedente est perimee.</summary>
    public InstructionTicket Submit(string utterance, int seed)
    {
        var ticket = new InstructionTicket(++_issued, utterance ?? string.Empty, seed, Context(seed));

        Current = null;
        Pending = ticket;
        State = ProposalState.Waiting;
        LastReason = null;

        return ticket;
    }

    /// <summary>
    /// La reponse d'une traduction. Elle n'est retenue que si son ticket est le ticket courant ; une
    /// reponse acceptee devient une proposition, et rien n'est ajoute.
    /// </summary>
    /// <returns>Faux si la reponse est perimee et a ete ignoree.</returns>
    public bool Receive(InstructionTicket ticket, InstructionOutcome outcome, int? seed = null)
    {
        ArgumentNullException.ThrowIfNull(ticket);
        ArgumentNullException.ThrowIfNull(outcome);

        if (!ReferenceEquals(ticket, Pending)) return false;

        if (!string.Equals(ticket.Context, Context(seed ?? ticket.Seed), StringComparison.Ordinal))
        {
            Invalidate("Le contexte a change : la proposition precedente ne vaut plus.");
            return false;
        }

        Pending = null;

        if (!outcome.Accepted || outcome.Constraint is null)
        {
            State = ProposalState.Refused;
            LastReason = outcome.Reason;
            return true;
        }

        // Le portillon 1, sur le domaine source : ce qui s'affiche doit etre ce qui s'appliquerait.
        var grammar = ConstraintGrammar.Parse(outcome.Constraint, _instructions.Source, _instructions.Settings);

        if (!grammar.Accepted)
        {
            State = ProposalState.Refused;
            LastReason = RefusalLabels.For(RefusalLabels.Grammar);
            return true;
        }

        Current = new InstructionProposal(
            ticket,
            ticket.Utterance,
            grammar.Constraint!.Text,
            ConstraintParaphrase.Describe(grammar.Constraint, _instructions.Source),
            outcome.Source);

        State = ProposalState.Proposed;

        return true;
    }

    /// <summary>
    /// La phrase de la saisie a change. Si elle n'est plus celle de la proposition ou de l'attente,
    /// les deux sont perimees : on n'applique pas la traduction d'une autre phrase que celle a l'ecran.
    /// </summary>
    public void Edit(string utterance)
    {
        string? shown = Current?.Utterance ?? Pending?.Utterance;
        if (shown is null) return;

        if (!string.Equals(shown, utterance, StringComparison.Ordinal))
            Invalidate("La phrase a change : la proposition precedente ne vaut plus.");
    }

    /// <summary>Perime l'attente et la proposition, sans rien toucher aux contraintes actives.</summary>
    public void Invalidate(string reason)
    {
        if (Pending is null && Current is null) return;

        Pending = null;
        Current = null;
        State = ProposalState.Invalidated;
        LastReason = reason;
    }

    /// <summary>Le joueur refuse la proposition. Le domaine et les contraintes actives restent ce qu'ils etaient.</summary>
    public void Cancel()
    {
        if (Pending is null && Current is null) return;

        Pending = null;
        Current = null;
        State = ProposalState.Cancelled;
        LastReason = null;
    }

    /// <summary>
    /// Le joueur confirme. La proposition est revalidee dans le contexte courant — portillons 1 et 2,
    /// et meme graine, memes contraintes actives qu'a la soumission — puis ajoutee une seule fois.
    /// </summary>
    /// <returns>L'entree du journal, ou <c>null</c> s'il n'y avait rien a appliquer ou si le contexte a change.</returns>
    public InstructionEntry? Apply(int seed)
    {
        var proposal = Current;
        if (proposal is null) return null;

        Current = null;

        if (!string.Equals(proposal.Ticket.Context, Context(seed), StringComparison.Ordinal))
        {
            State = ProposalState.Invalidated;
            LastReason = "Le contexte a change depuis la traduction : proposition retiree, rien n'a ete ajoute.";
            return null;
        }

        var entry = _instructions.Add(proposal.Constraint, utterance: proposal.Utterance);

        State = entry.Accepted ? ProposalState.Applied : ProposalState.Refused;
        LastReason = entry.Accepted ? null : entry.Reason;

        return entry;
    }

    /// <summary>
    /// Une instruction pre-ecrite, ou une contrainte tapee dans la grammaire fermee service coupe : elle
    /// s'ajoute sans proposition. Le contexte change, donc une proposition en cours est perimee.
    /// </summary>
    public InstructionEntry AddDirect(string text, string? utterance = null)
    {
        var entry = _instructions.Add(text, utterance: utterance);

        if (entry.Accepted) Invalidate("Une autre consigne a ete ajoutee : la proposition precedente ne vaut plus.");

        return entry;
    }

    /// <summary>Retire une contrainte active ; une proposition en cours est perimee.</summary>
    public bool Remove(string constraintText)
    {
        bool removed = _instructions.Remove(constraintText);

        if (removed) Invalidate("Une consigne a ete retiree : la proposition precedente ne vaut plus.");

        return removed;
    }
}
