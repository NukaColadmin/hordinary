using System.Globalization;
using Hordinary.AI.Planning.Pddl;

namespace Hordinary.AI.Instructions;

/// <summary>
/// La reformulation d'une contrainte en francais, pour que le joueur lise ce qu'il s'apprete a
/// appliquer (livrable 18, LLM01, LLM07).
///
/// <para>
/// Elle est <b>deterministe</b> et ne doit rien au modele : chaque mot vient du glossaire du domaine
/// (<c>config/planner_domain.json</c>), le meme qui donne son sens a chaque symbole cote service. C'est
/// ce qui la rend digne de confiance la ou le texte d'un modele ne l'etait pas — une traduction fausse
/// mais bien typee se lit fausse. Le cas d'ecole est
/// <c>require_before(equipped(objective), AttackWithWeapon)</c>, rendu pour « Equipez une arme avant
/// d'attaquer » : le portillon 1 l'accepte, puisque <c>objective</c> est bien un <c>item</c>, et seule
/// la reformulation dit au joueur que la regle parle de « ce que la mission envoie chercher ».
/// </para>
///
/// <para>
/// Un symbole sans definition est rendu sous son nom, entre crochets : c'est visible, et le test du
/// glossaire livre exige qu'il n'y en ait aucun.
/// </para>
/// </summary>
public static class ConstraintParaphrase
{
    public static string Describe(TacticalConstraint constraint, PddlDomain domain)
    {
        ArgumentNullException.ThrowIfNull(constraint);
        ArgumentNullException.ThrowIfNull(domain);

        var glossary = domain.Glossary;

        return constraint.Form switch
        {
            ConstraintForm.RequireBefore =>
                $"Avant de {Action(constraint.Target!, glossary)}, il faudra que ceci soit vrai : {Fact(constraint.Predicate!, glossary)}.",
            ConstraintForm.RequireAfter => After(constraint, domain, glossary),
            ConstraintForm.Forbid =>
                $"Interdit a tous : {Action(constraint.Target!, glossary)}.",
            ConstraintForm.RequireAlways =>
                $"En permanence, il faudra que ceci reste vrai : {Fact(constraint.Predicate!, glossary)}.",
            ConstraintForm.Penalize when constraint.Factor == 1f =>
                $"Le multiplicateur de cout vaut 1 pour {Action(constraint.Target!, glossary)}.",
            ConstraintForm.Penalize when constraint.Factor > 1f =>
                $"A eviter (cout multiplie par {Factor(constraint.Factor)}) : {Action(constraint.Target!, glossary)}.",
            ConstraintForm.Penalize =>
                $"A privilegier (cout multiplie par {Factor(constraint.Factor)}) : {Action(constraint.Target!, glossary)}.",
            _ => $"[{constraint.Text}]",
        };
    }

    /// <summary>
    /// <c>require_after</c> dit ce que le compilateur en fera, pas ce que le mot « apres » suggere
    /// (revue du livrable 18). L'ancien libelle — « apres avoir pu attaquer, il faudra rendre vrai :
    /// arme » — laissait croire qu'on pourrait s'armer plus tard. Le fait est exige a l'instant ou
    /// l'action se termine : si elle ne l'etablit pas, il doit deja etre vrai avant elle ; si elle le
    /// retire, la regle est refusee. Les trois lectures viennent de
    /// <see cref="DomainCompiler.ReadAfter"/>, donc de la regle meme qui compile.
    /// </summary>
    private static string After(TacticalConstraint constraint, PddlDomain domain, IReadOnlyDictionary<string, string> glossary)
    {
        string action = Action(constraint.Target!, glossary);
        string fact = Fact(constraint.Predicate!, glossary);

        return DomainCompiler.ReadAfter(constraint, domain) switch
        {
            AfterReading.Precondition =>
                $"Des la fin de l'action ({action}), il faudra que ceci soit vrai : {fact}. "
                + $"L'action ne le rend pas vrai d'elle-meme : il faudra donc qu'il le soit deja avant de {action}.",
            AfterReading.Impossible =>
                $"Impossible a tenir : l'action ({action}) retire ce qui devrait etre vrai juste apres elle : {fact}. "
                + "La regle sera refusee.",
            _ =>
                $"Des la fin de l'action ({action}), ceci sera vrai : {fact}. L'action le rend vrai d'elle-meme : la regle ne change rien.",
        };
    }

    private static string Factor(float factor) => factor.ToString("R", CultureInfo.InvariantCulture);

    private static string Fact(PddlAtom atom, IReadOnlyDictionary<string, string> glossary)
    {
        string meaning = $"« {Mean(atom.Predicate, glossary)} »";

        if (atom.Arguments.Count == 0) return meaning;

        // Chaque argument avec son sens : c'est ce qui fait voir « objective = ce que la mission
        // envoie chercher » la ou le joueur attendait une arme.
        return meaning + " (" + string.Join(" ; ", atom.Arguments.Select(argument => $"{argument} = {Mean(argument, glossary)}")) + ")";
    }

    private static string Action(ActionTarget target, IReadOnlyDictionary<string, string> glossary)
    {
        if (!target.IsClass) return Mean(target.Schema ?? "?", glossary);

        string category = Mean(target.Category ?? "?", glossary);

        return string.Equals(target.Family, ActionFamilies.Enter, StringComparison.OrdinalIgnoreCase)
            ? $"entrer dans un lieu de la categorie « {category} »"
            : $"se rendre dans un lieu de la categorie « {category} »";
    }

    private static string Mean(string name, IReadOnlyDictionary<string, string> glossary)
        => glossary.TryGetValue(name, out string? meaning) && !string.IsNullOrWhiteSpace(meaning) ? meaning : $"[{name}]";
}
