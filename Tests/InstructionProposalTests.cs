using Hordinary.AI.Instructions;
using Hordinary.AI.Planning;
using Hordinary.AI.Planning.Pddl;
using Hordinary.Config;

namespace Hordinary.Tests;

/// <summary>
/// La proposition et sa confirmation (livrable 18, lot L5 — LLM01, LLM03, LLM07).
///
/// <para>
/// Le panneau ajoutait la contrainte des le retour du service, cache compris. Ces tests verrouillent
/// l'inverse : une traduction est une proposition lisible, et seul le geste du joueur l'ajoute — une
/// fois, apres revalidation dans le contexte courant.
/// </para>
/// </summary>
public class InstructionProposalTests
{
    private static readonly PddlDomain Domain = PddlDomainBuilder.From(PlanningDomain.FromJson(DemoMap.ReadConfig("planner_domain.json")));

    private static readonly InstructionSettings Delivered = GameConfig.FromJson(DemoMap.ReadConfig("game_config.json")).Instructions;

    private static readonly InstructionPresetCatalogue Presets = InstructionPresetCatalogue.FromJson(DemoMap.ReadConfig("instruction_presets.json"));

    private static readonly InstructionSettings Translating = Delivered with { Enabled = true };

    /// <summary>Le contresens du livrable 17 : « Equipez une arme avant d'attaquer » rendu sur l'objet de la mission.</summary>
    private const string Misreading = "require_before(equipped(objective), AttackWithWeapon)";

    private static InstructionOutcome Accepted(string constraint, InstructionSource source = InstructionSource.Service)
        => new(true, constraint, constraint, source, false) { Code = "proposition" };

    private static (TacticalInstructions Instructions, InstructionProposals Proposals) Fresh()
    {
        var instructions = new TacticalInstructions(Domain, Translating);
        return (instructions, new InstructionProposals(instructions));
    }

    [Fact]
    public void Une_traduction_acceptee_devient_une_proposition_et_non_une_contrainte_active()
    {
        var (instructions, proposals) = Fresh();

        var ticket = proposals.Submit("Ne cassez aucune vitre.", 7);
        Assert.True(proposals.Receive(ticket, Accepted("forbid(BreakWindow)")));

        Assert.Equal(ProposalState.Proposed, proposals.State);
        Assert.NotNull(proposals.Current);
        Assert.Equal("forbid(BreakWindow)", proposals.Current!.Constraint);
        Assert.Equal("Ne cassez aucune vitre.", proposals.Current.Utterance);
        Assert.Empty(instructions.Active);
        Assert.Same(Domain, instructions.Compiled);
    }

    [Fact]
    public void Appliquer_revalide_dans_le_contexte_courant_puis_ajoute_une_seule_fois()
    {
        var (instructions, proposals) = Fresh();

        var ticket = proposals.Submit("Regroupez-vous avant d'entrer.", 7);
        proposals.Receive(ticket, Accepted("require_before(at(agent, group), enter:building)"));

        var entry = proposals.Apply(7);

        Assert.NotNull(entry);
        Assert.True(entry!.Accepted, entry.Reason);
        Assert.Single(instructions.Active);
        Assert.Equal("Regroupez-vous avant d'entrer.", instructions.Active[0].Utterance);
        Assert.True(instructions.Compiled.Actions.Count > Domain.Actions.Count, "La contrainte appliquee n'a pas ete compilee.");
        Assert.Equal(ProposalState.Applied, proposals.State);
        Assert.Single(instructions.Log.Entries);
    }

    /// <summary>
    /// Une proposition ne vaut que dans le contexte ou elle a ete demandee : une contrainte ajoutee
    /// entre-temps par un autre chemin la perime, et appliquer n'ajoute rien.
    /// </summary>
    [Fact]
    public void Appliquer_dans_un_contexte_change_n_ajoute_rien()
    {
        var instructions = new TacticalInstructions(Domain, Translating with { MaxActiveConstraints = 1 });
        var proposals = new InstructionProposals(instructions);

        var ticket = proposals.Submit("Ne cassez aucune vitre.", 7);
        proposals.Receive(ticket, Accepted("forbid(BreakWindow)"));

        // Le contexte change par un autre chemin que le panneau : l'empreinte n'est plus la meme.
        instructions.Add("forbid(ForceDoor)", utterance: "Ne forcez aucune porte.");

        Assert.Null(proposals.Apply(7));
        Assert.Equal(ProposalState.Invalidated, proposals.State);
        Assert.Single(instructions.Active);
    }

    [Fact]
    public void Appliquer_deux_fois_n_ajoute_qu_une_fois()
    {
        var (instructions, proposals) = Fresh();

        var ticket = proposals.Submit("Ne cassez aucune vitre.", 7);
        proposals.Receive(ticket, Accepted("forbid(BreakWindow)"));

        Assert.NotNull(proposals.Apply(7));
        Assert.Null(proposals.Apply(7));
        Assert.Single(instructions.Active);
    }

    [Fact]
    public void Annuler_conserve_l_ensemble_initial_des_contraintes_et_le_domaine()
    {
        var (instructions, proposals) = Fresh();
        var preset = Presets.Presets.First();
        proposals.AddDirect(preset.Constraint, preset.Label);

        var before = instructions.Active.Select(constraint => constraint.Text).ToList();
        var compiled = instructions.Compiled;
        string rendered = PddlWriter.Render(compiled);
        string hash = DomainDigest.HashOf(compiled);

        var ticket = proposals.Submit("Equipez une arme avant d'attaquer.", 7);
        proposals.Receive(ticket, Accepted(Misreading));
        proposals.Cancel();

        Assert.Equal(ProposalState.Cancelled, proposals.State);
        Assert.Null(proposals.Current);
        Assert.Equal(before, instructions.Active.Select(constraint => constraint.Text));
        Assert.Same(compiled, instructions.Compiled);
        Assert.Equal(rendered, PddlWriter.Render(instructions.Compiled));
        Assert.Equal(hash, DomainDigest.HashOf(instructions.Compiled));
        Assert.Null(proposals.Apply(7));
    }

    [Fact]
    public void Modifier_la_phrase_invalide_la_proposition()
    {
        var (instructions, proposals) = Fresh();

        var ticket = proposals.Submit("Ne cassez aucune vitre.", 7);
        proposals.Receive(ticket, Accepted("forbid(BreakWindow)"));

        proposals.Edit("Ne cassez aucune vitre.");
        Assert.Equal(ProposalState.Proposed, proposals.State);

        // Meme si la normalisation retient la meme traduction, le texte affiche a change.
        proposals.Edit("  ne cassez   aucune vitre. ");

        Assert.Equal(ProposalState.Invalidated, proposals.State);
        Assert.Null(proposals.Current);
        Assert.Null(proposals.Apply(7));
        Assert.Empty(instructions.Active);
    }

    [Fact]
    public void Changer_de_graine_ou_de_contraintes_actives_invalide_la_proposition()
    {
        var (instructions, proposals) = Fresh();

        var ticket = proposals.Submit("Ne cassez aucune vitre.", 7);
        proposals.Receive(ticket, Accepted("forbid(BreakWindow)"));

        Assert.Null(proposals.Apply(8));
        Assert.Equal(ProposalState.Invalidated, proposals.State);
        Assert.Empty(instructions.Active);

        ticket = proposals.Submit("Ne cassez aucune vitre.", 7);
        proposals.Receive(ticket, Accepted("forbid(BreakWindow)"));

        var preset = Presets.Presets.First();
        proposals.AddDirect(preset.Constraint, preset.Label);

        Assert.Equal(ProposalState.Invalidated, proposals.State);
        Assert.Null(proposals.Apply(7));
        Assert.Single(instructions.Active);
    }

    [Fact]
    public void Une_reponse_arrivee_apres_invalidation_est_ignoree()
    {
        var (instructions, proposals) = Fresh();

        var stale = proposals.Submit("Ne cassez aucune vitre.", 7);
        proposals.Edit("Restez groupes.");

        Assert.False(proposals.Receive(stale, Accepted("forbid(BreakWindow)")));
        Assert.Equal(ProposalState.Invalidated, proposals.State);
        Assert.Null(proposals.Current);

        // Une seconde soumission rend la premiere perimee de la meme facon.
        var first = proposals.Submit("Ne cassez aucune vitre.", 7);
        var second = proposals.Submit("Ne forcez aucune porte.", 7);

        Assert.False(proposals.Receive(first, Accepted("forbid(BreakWindow)")));
        Assert.True(proposals.Receive(second, Accepted("forbid(ForceDoor)")));
        Assert.Equal("forbid(ForceDoor)", proposals.Current!.Constraint);
        Assert.Empty(instructions.Active);
    }

    [Fact]
    public void La_reponse_est_ignoree_si_la_graine_a_change_pendant_la_traduction()
    {
        var (instructions, proposals) = Fresh();
        var ticket = proposals.Submit("Ne cassez aucune vitre.", 7);

        Assert.False(proposals.Receive(ticket, Accepted("forbid(BreakWindow)"), seed: 8));
        Assert.Equal(ProposalState.Invalidated, proposals.State);
        Assert.Null(proposals.Current);
        Assert.Empty(instructions.Active);
    }

    [Fact]
    public async Task Un_resultat_en_cache_demande_aussi_confirmation()
    {
        var (instructions, proposals) = Fresh();

        var broker = new InstructionBroker(Translating, (_, _) => Task.FromResult<InstructionReply?>(new InstructionReply
        {
            Status = InstructionReply.StatusConstraint,
            Constraint = new ServiceConstraint("forbid", null, "BreakWindow"),
            PolicyId = "pol-a",
            Judge = "off",
        }));

        var first = proposals.Submit("Ne cassez aucune vitre.", 7);
        proposals.Receive(first, await broker.TranslateAsync("Ne cassez aucune vitre.", 7, Domain, instructions.Active));
        proposals.Cancel();

        var again = proposals.Submit("Ne cassez aucune vitre.", 7);
        var cached = await broker.TranslateAsync("Ne cassez aucune vitre.", 7, Domain, instructions.Active);
        proposals.Receive(again, cached);

        Assert.Equal(InstructionSource.Cache, cached.Source);
        Assert.Equal(1, broker.Calls);
        Assert.Equal(ProposalState.Proposed, proposals.State);
        Assert.Equal(InstructionSource.Cache, proposals.Current!.Source);
        Assert.Empty(instructions.Active);
    }

    /// <summary>
    /// Le critere du livrable : le contresens « arme / objet de mission » est lisible avant tout ajout.
    /// La contrainte est bien typee — <c>objective</c> est un <c>item</c> — et le portillon 1 l'accepte ;
    /// seule la reformulation dit qu'elle parle de ce que la mission envoie chercher.
    /// </summary>
    [Fact]
    public void La_reformulation_du_contresens_nomme_l_objet_de_la_mission()
    {
        var (instructions, proposals) = Fresh();

        var ticket = proposals.Submit("Equipez une arme avant d'attaquer.", 7);
        proposals.Receive(ticket, Accepted(Misreading));

        string paraphrase = proposals.Current!.Paraphrase;

        Assert.Contains(Domain.Glossary["objective"], paraphrase);
        Assert.Contains(Domain.Glossary["equipped"], paraphrase);
        Assert.Contains(Domain.Glossary["AttackWithWeapon"], paraphrase);
        Assert.StartsWith("Avant de ", paraphrase);
        Assert.Empty(instructions.Active);
    }

    /// <summary>
    /// Revue du livrable 18, P2 : « apres avoir pu attaquer, il faudra rendre vrai : arme » laissait
    /// croire qu'on s'armerait ensuite. La reformulation dit ce que le compilateur fera, et chacune des
    /// trois lectures est confrontee a la compilation elle-meme, sur le domaine livre.
    /// </summary>
    [Theory]
    [InlineData("armed", "AttackWithWeapon", AfterReading.Precondition, "deja avant de")]
    [InlineData("threat_handled", "AttackWithWeapon", AfterReading.AlreadyEstablished, "ne change rien")]
    [InlineData("objective_collected", "DropItem", AfterReading.Impossible, "refusee")]
    public void La_reformulation_de_require_after_dit_que_le_fait_est_exige_immediatement(
        string fact, string schema, AfterReading reading, string announced)
    {
        var atom = new PddlAtom(fact);
        var constraint = TacticalConstraint.RequireAfter(atom, ActionTarget.OfSchema(schema));

        string paraphrase = ConstraintParaphrase.Describe(constraint, Domain);
        var compiled = DomainCompiler.Compile(Domain, [constraint]);

        Assert.Equal(reading, DomainCompiler.ReadAfter(constraint, Domain));
        Assert.Contains(announced, paraphrase);
        Assert.Contains(Domain.Glossary[fact], paraphrase);
        Assert.DoesNotContain("rendre vrai", paraphrase);

        bool Requires(PddlDomain domain) => domain.Actions.Single(action => action.Name == schema)
            .Precondition.Conjuncts.Any(part => part.ToString() == atom.ToString());

        switch (reading)
        {
            case AfterReading.Precondition:
                Assert.True(compiled.Accepted);
                Assert.True(Requires(compiled.Domain) && !Requires(Domain), $"« {fact} » devait entrer dans la precondition de {schema}.");
                break;
            case AfterReading.AlreadyEstablished:
                Assert.True(compiled.Accepted);
                Assert.Equal(Requires(Domain), Requires(compiled.Domain));
                break;
            case AfterReading.Impossible:
                Assert.False(compiled.Accepted);
                break;
        }
    }

    [Fact]
    public void Chaque_forme_et_chaque_symbole_ont_une_reformulation_deterministe()
    {
        var vocabulary = Domain.Vocabulary.ToList();
        var targets = Domain.Actions.Select(action => ActionTarget.OfSchema(action.Name))
            .Concat(Domain.LocationKinds.SelectMany(kind => new[]
            {
                ActionTarget.OfClass(ActionFamilies.Enter, kind),
                ActionTarget.OfClass(ActionFamilies.Move, kind),
            }))
            .ToList();

        var anyTarget = ActionTarget.OfSchema("ForceDoor");
        var anyFact = new PddlAtom("armed");

        foreach (var predicate in Domain.Predicates)
        {
            string[] arguments = predicate.ParameterTypes
                .Select(type => vocabulary.Where(entry => PddlDomain.TypeFits(entry.Type, type)).Select(entry => entry.Name).FirstOrDefault() ?? "agent")
                .ToArray();
            var atom = new PddlAtom(predicate.Name, arguments);

            foreach (var constraint in new[]
            {
                TacticalConstraint.RequireBefore(atom, anyTarget),
                TacticalConstraint.RequireAfter(atom, anyTarget),
                TacticalConstraint.RequireAlways(atom),
            })
            {
                string once = ConstraintParaphrase.Describe(constraint, Domain);
                Assert.Equal(once, ConstraintParaphrase.Describe(constraint, Domain));
                Assert.Contains(Domain.Glossary[predicate.Name], once);
            }
        }

        foreach (var target in targets)
        {
            foreach (var constraint in new[]
            {
                TacticalConstraint.RequireBefore(anyFact, target),
                TacticalConstraint.Forbid(target),
                TacticalConstraint.Penalize(target, 3f),
                TacticalConstraint.Penalize(target, 0.5f),
            })
            {
                string once = ConstraintParaphrase.Describe(constraint, Domain);
                Assert.Equal(once, ConstraintParaphrase.Describe(constraint, Domain));
                Assert.Contains(Domain.Glossary[target.IsClass ? target.Category! : target.Schema!], once);
                Assert.DoesNotContain("[", once);
            }
        }
    }

    [Fact]
    public void Une_instruction_pre_ecrite_s_ajoute_sans_proposition()
    {
        var (instructions, proposals) = Fresh();
        var preset = Presets.Presets.First();

        var entry = proposals.AddDirect(preset.Constraint, preset.Label);

        Assert.True(entry.Accepted, entry.Reason);
        Assert.Single(instructions.Active);
        Assert.Equal(ProposalState.Idle, proposals.State);
        Assert.Null(proposals.Current);
    }

    /// <summary>
    /// Service coupe, la saisie attend la grammaire fermee, et ce que le joueur a tape s'applique tel
    /// quel : il n'y a rien a lui faire relire. Le courtier, lui, ne propose rien et n'appelle personne.
    /// </summary>
    [Fact]
    public async Task Service_coupe_la_grammaire_fermee_s_ajoute_directement()
    {
        var instructions = new TacticalInstructions(Domain, Delivered);
        var proposals = new InstructionProposals(instructions);
        var broker = new InstructionBroker(Delivered, (_, _) => throw new InvalidOperationException("appel interdit"));

        var outcome = await broker.TranslateAsync("forbid(BreakWindow)", 7, Domain);
        Assert.Equal(InstructionSource.Disabled, outcome.Source);
        Assert.Equal(0, broker.Calls);

        var entry = proposals.AddDirect("forbid(BreakWindow)");

        Assert.True(entry.Accepted, entry.Reason);
        Assert.Single(instructions.Active);
        Assert.Equal(ProposalState.Idle, proposals.State);
    }
}
