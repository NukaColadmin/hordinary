using Godot;
using Hordinary.AI.Instructions;
using Hordinary.AI.Planning.Pddl;
using Hordinary.Instructions;

namespace Hordinary.UI;

/// <summary>
/// Les instructions tactiques de la mission (livrables 15 et 18).
///
/// <para>
/// Le panneau ne decide de rien et ne compile rien lui-meme : il appelle
/// <see cref="InstructionProposals"/> et <see cref="TacticalInstructions"/>, qui font passer les
/// portillons dans <c>Hordinary.Core</c>, et il affiche ce qui en revient — la contrainte acceptee, ses
/// avertissements, ou le refus avec sa raison. Un systeme qui n'affiche que ses succes ne prouve rien :
/// le refus est montre au meme endroit que l'acceptation, et le journal garde les deux.
/// </para>
///
/// <para>
/// La saisie accepte deux choses selon <c>instructions.enabled</c>. Service coupe, elle attend une
/// contrainte de la <b>grammaire fermee</b>, ajoutee telle quelle. Service actif, elle attend du
/// <b>francais</b>, que le service traduit — et depuis le livrable 18, la traduction est une
/// <b>proposition</b> : la phrase, sa reformulation deterministe et la contrainte s'affichent, et rien
/// n'est ajoute tant que le joueur n'a pas appuye sur <b>Appliquer</b>. <b>Annuler</b>, modifier la
/// phrase, changer d'instructions actives ou de graine la retirent ; une reponse arrivee apres est
/// ignoree. Le cache n'y fait pas exception.
/// </para>
///
/// <para>
/// Les instructions pre-ecrites ne passent pas par une proposition : le joueur a choisi lui-meme le
/// texte exact qui s'applique.
/// </para>
/// </summary>
public partial class InstructionPanel : VBoxContainer
{
    private static readonly Color Ink = new(0.93f, 0.9f, 0.85f);
    private static readonly Color Heading = new(0.92f, 0.72f, 0.4f);
    private static readonly Color Faint = new(0.68f, 0.63f, 0.56f);
    private static readonly Color Good = new(0.62f, 0.88f, 0.55f);
    private static readonly Color Warn = new(0.95f, 0.78f, 0.36f);
    private static readonly Color Bad = new(0.9f, 0.4f, 0.36f);

    private InstructionProposals _proposals = null!;
    private InstructionPresetCatalogue _presets = InstructionPresetCatalogue.Empty;
    private InstructionSettings _settings = new();
    private InstructionClient? _client;
    private PddlDomain _domain = null!;
    private Func<int> _seed = () => 0;

    private readonly Dictionary<string, Button> _toggles = new(StringComparer.OrdinalIgnoreCase);

    private VBoxContainer _list = null!;
    private VBoxContainer _active = null!;
    private VBoxContainer _proposal = null!;
    private Label _said = null!;
    private Label _meaning = null!;
    private Label _formal = null!;
    private Label _verdict = null!;
    private Label _counter = null!;
    private LineEdit _entry = null!;
    private CancellationTokenSource? _translation;
    private bool _updating;

    public event Action? Changed;

    /// <summary>
    /// Ce que le joueur voit, au moment ou il le voit : un genre (<c>attente</c>, <c>proposition</c>,
    /// <c>refus</c>, <c>repli</c>, <c>applique</c>, <c>annule</c>, <c>invalide</c>) et le texte affiche.
    /// Le pilote headless du livrable 18 s'y abonne pour mesurer la latence jusqu'au verdict visible.
    /// </summary>
    public event Action<string, string>? Shown;

    /// <summary>La demonstration privilegie la saisie ; les exemples se deploient a la demande.</summary>
    public bool Compact { get; set; }

    private TacticalInstructions? Instructions => _proposals?.Instructions;

    /// <summary>Les contraintes retenues, dans la grammaire fermee. C'est ce qui part en mission.</summary>
    public IReadOnlyList<string> Constraints
        => [.. Instructions?.Active.Select(constraint => constraint.Text) ?? []];

    /// <summary>Ce que le joueur a dit, pour le bilan de la mission.</summary>
    public IReadOnlyList<string> Utterances
        => [.. Instructions?.Active.Select(constraint => constraint.Utterance ?? constraint.Text) ?? []];

    /// <summary>La proposition en cours, pour le pilote headless ; <c>null</c> s'il n'y en a pas.</summary>
    public InstructionProposal? Proposal => _proposals?.Current;

    public ProposalState State => _proposals?.State ?? ProposalState.Idle;

    public InstructionPanel()
    {
        AddThemeConstantOverride("separation", 5);
    }

    /// <param name="client">
    /// Le service de langage, quand il y en a un. Absent — c'est le cas livre — la saisie reste celle
    /// de la grammaire fermee et rien n'est emis sur le reseau.
    /// </param>
    /// <param name="seed">
    /// La graine de la mission, lue au moment de la traduction et de l'application, et non a la
    /// construction : le joueur peut la changer apres avoir ouvert le panneau, et une proposition faite
    /// sous une autre graine ne s'applique pas.
    /// </param>
    public void Configure(
        PddlDomain domain,
        InstructionPresetCatalogue? presets,
        InstructionSettings? settings,
        InstructionClient? client = null,
        Func<int>? seed = null)
    {
        ArgumentNullException.ThrowIfNull(domain);

        _domain = domain;
        _presets = presets ?? InstructionPresetCatalogue.Empty;
        _settings = settings ?? new InstructionSettings();
        _client = client;
        _seed = seed ?? (() => 0);
        _proposals = new InstructionProposals(new TacticalInstructions(domain, _settings));

        var heading = new Label { Text = Compact ? "VOTRE CONSIGNE" : "INSTRUCTIONS TACTIQUES (OPTIONNELLES)" };
        heading.AddThemeFontSizeOverride("font_size", Compact ? 16 : 13);
        heading.AddThemeColorOverride("font_color", Heading);
        AddChild(heading);

        var hint = new Label
        {
            Text = _settings.Enabled
                ? "Une regle pour toute l'equipe. La traduction vous est proposee : rien ne change avant que vous l'appliquiez."
                : "Service de langage coupe : les instructions pre-ecrites portent les memes contraintes "
                + "et passent les memes portillons.",
            AutowrapMode = TextServer.AutowrapMode.WordSmart,
        };
        hint.AddThemeFontSizeOverride("font_size", 11);
        hint.AddThemeColorOverride("font_color", Faint);
        hint.Visible = !Compact;
        AddChild(hint);

        if (!Compact) BuildPresets();
        BuildEntry();

        _verdict = new Label { AutowrapMode = TextServer.AutowrapMode.WordSmart };
        _verdict.AddThemeFontSizeOverride("font_size", Compact ? 14 : 11);
        _verdict.AddThemeColorOverride("font_color", Faint);
        AddChild(_verdict);

        BuildProposal();

        _active = new VBoxContainer();
        _active.AddThemeConstantOverride("separation", 2);
        AddChild(_active);

        if (Compact) BuildPresets();

        Refresh();
    }

    /// <summary>
    /// Les instructions pre-ecrites de <c>config/instruction_presets.json</c>, une case a cocher
    /// chacune. Le libelle est la phrase qu'un joueur aurait tapee ; la contrainte qu'elle vaut est
    /// montree a cote, parce que c'est elle qui est appliquee et qu'il n'y a rien a cacher.
    /// </summary>
    private void BuildPresets()
    {
        if (_presets.Presets.Count == 0 || (!_settings.PresetsWhenDisabled && !_settings.Enabled)) return;

        _list = new VBoxContainer();
        _list.AddThemeConstantOverride("separation", 2);

        if (Compact)
        {
            var show = new Button { Text = "+ Consignes pre-ecrites", ToggleMode = true,
                Alignment = HorizontalAlignment.Left };
            show.AddThemeFontSizeOverride("font_size", 12);
            show.Toggled += open =>
            {
                _list.Visible = open;
                show.Text = $"{(open ? "−" : "+")} Consignes pre-ecrites";
            };
            AddChild(show);
            _list.Visible = false;
        }

        AddChild(_list);

        foreach (var preset in _presets.Presets)
        {
            var row = new HBoxContainer();
            row.AddThemeConstantOverride("separation", 6);
            _list.AddChild(row);

            var toggle = new Button
            {
                Text = preset.Label,
                ToggleMode = true,
                CustomMinimumSize = new Vector2(0, 26),
                SizeFlagsHorizontal = SizeFlags.ExpandFill,
                Alignment = HorizontalAlignment.Left,
            };

            toggle.AddThemeFontSizeOverride("font_size", 11);
            UiSkin.DressRow(toggle);
            toggle.Toggled += on => OnPresetToggled(preset, on);

            row.AddChild(toggle);
            _toggles[preset.Id] = toggle;

            var formal = new Label { Text = preset.Constraint };
            formal.AddThemeFontSizeOverride("font_size", 10);
            formal.AddThemeColorOverride("font_color", Faint);
            row.AddChild(formal);
        }
    }

    /// <summary>
    /// La saisie. Service coupe, elle attend une contrainte de la grammaire fermee — les cinq formes,
    /// et rien d'autre. Service actif, elle attend du francais et le fait traduire, et la traduction
    /// revient en proposition.
    /// </summary>
    private void BuildEntry()
    {
        var row = new HBoxContainer();
        row.AddThemeConstantOverride("separation", 6);
        AddChild(row);

        _entry = new LineEdit
        {
            Name = "InstructionEntry",
            PlaceholderText = Translating
                ? Compact ? "Ex. Soignez les blesses avant d'entrer." : "Avant d'entrer dans un batiment, regroupez-vous."
                : ConstraintGrammar.Forms(),
            MaxLength = _settings.MaxChars,
            SizeFlagsHorizontal = SizeFlags.ExpandFill,
            CustomMinimumSize = new Vector2(0, Compact ? 38 : 0),
        };

        _entry.AddThemeFontSizeOverride("font_size", Compact ? 15 : 11);
        _entry.AddThemeColorOverride("font_color", Ink);
        _entry.TextSubmitted += _ => Submit();
        _entry.TextChanged += OnTextChanged;
        row.AddChild(_entry);

        _counter = new Label();
        _counter.AddThemeFontSizeOverride("font_size", 10);
        _counter.AddThemeColorOverride("font_color", Faint);
        row.AddChild(_counter);

        var add = new Button { Text = Translating ? "TRADUIRE" : "AJOUTER", CustomMinimumSize = new Vector2(84, 26) };
        add.AddThemeFontSizeOverride("font_size", 10);
        UiSkin.DressRow(add);
        add.Pressed += Submit;
        row.AddChild(add);

        UpdateCounter();
    }

    /// <summary>
    /// La proposition : la phrase du joueur, ce que la contrainte veut dire en mots du glossaire, la
    /// contrainte elle-meme, et les deux gestes. Masquee tant qu'il n'y a rien a decider.
    /// </summary>
    private void BuildProposal()
    {
        _proposal = new VBoxContainer { Name = "Proposal", Visible = false };
        _proposal.AddThemeConstantOverride("separation", 3);
        AddChild(_proposal);

        _said = new Label { AutowrapMode = TextServer.AutowrapMode.WordSmart };
        _said.AddThemeFontSizeOverride("font_size", Compact ? 13 : 11);
        _said.AddThemeColorOverride("font_color", Faint);
        _proposal.AddChild(_said);

        _meaning = new Label { AutowrapMode = TextServer.AutowrapMode.WordSmart };
        _meaning.AddThemeFontSizeOverride("font_size", Compact ? 15 : 12);
        _meaning.AddThemeColorOverride("font_color", Ink);
        _proposal.AddChild(_meaning);

        _formal = new Label { AutowrapMode = TextServer.AutowrapMode.WordSmart };
        _formal.AddThemeFontSizeOverride("font_size", Compact ? 13 : 10);
        _formal.AddThemeColorOverride("font_color", Warn);
        _proposal.AddChild(_formal);

        var buttons = new HBoxContainer();
        buttons.AddThemeConstantOverride("separation", 8);
        _proposal.AddChild(buttons);

        var apply = new Button { Text = "APPLIQUER", CustomMinimumSize = new Vector2(96, 28) };
        apply.AddThemeFontSizeOverride("font_size", 11);
        UiSkin.DressRow(apply);
        apply.Pressed += ApplyProposal;
        buttons.AddChild(apply);

        var cancel = new Button { Text = "ANNULER", CustomMinimumSize = new Vector2(96, 28) };
        cancel.AddThemeFontSizeOverride("font_size", 11);
        UiSkin.DressRow(cancel);
        cancel.Pressed += CancelProposal;
        buttons.AddChild(cancel);
    }

    private void OnPresetToggled(InstructionPreset preset, bool on)
    {
        if (_updating) return;

        if (!on)
        {
            Drop(preset.Constraint);
            return;
        }

        // La phrase du joueur et la contrainte partent ensemble : le bilan garde les deux, et un refus
        // qui ne citerait que la forme formelle ne dirait pas ce qu'on avait demande.
        var before = _proposals.State;
        var entry = _proposals.AddDirect(preset.Constraint, preset.Label);

        if (!entry.Accepted) Untoggle(preset.Id);

        Report(entry);
        ShowInvalidation(before);
    }

    private void OnTextChanged(string text)
    {
        var before = _proposals.State;
        _proposals.Edit(text);

        ShowInvalidation(before);

        UpdateCounter();
    }

    /// <summary>Vrai quand une phrase libre doit passer par le service avant d'etre une contrainte.</summary>
    private bool Translating => _settings.Enabled && _client is not null;

    /// <summary>Le meme geste que la touche Entree : pour le pilote headless, qui n'a pas de clavier.</summary>
    public void SubmitText(string text)
    {
        _entry.Text = text;
        OnTextChanged(_entry.Text);
        Submit();
    }

    private async void Submit()
    {
        string text = _entry.Text;
        if (string.IsNullOrWhiteSpace(text)) return;

        if (!Translating)
        {
            Apply(_proposals.AddDirect(text.Trim()));
            return;
        }

        // Une nouvelle phrase perime la precedente : sa reponse, si elle arrive, sera ignoree. Le
        // ticket le dit, pas un verrou de saisie — on peut donc corriger sa phrase pendant l'attente.
        var ticket = _proposals.Submit(text, _seed());
        _translation?.Cancel();
        using var translation = new CancellationTokenSource();
        _translation = translation;
        Show("attente", "Traduction en cours…", Faint);
        _proposal.Visible = false;

        InstructionOutcome outcome;
        try
        {
            outcome = await _client!.TranslateAsync(text, ticket.Seed, _domain, Instructions!.Active, translation.Token);
        }
        finally
        {
            if (ReferenceEquals(_translation, translation)) _translation = null;
        }

        // Perimee : la phrase, le contexte ou une autre soumission l'ont remplacee. Rien a afficher.
        if (translation.IsCancellationRequested || !IsInsideTree()) return;
        if (!_proposals.Receive(ticket, outcome, _seed()))
        {
            if (_proposals.State == ProposalState.Invalidated) ShowState();
            return;
        }

        if (_proposals.State == ProposalState.Proposed)
        {
            ShowState();
            Changed?.Invoke();
            return;
        }

        // Un refus du service n'est pas un refus de portillon : il n'a pas de numero, et lui en
        // inventer un ferait croire a une verification qui n'a pas eu lieu.
        string reason = _proposals.LastReason ?? outcome.Reason;
        bool fallback = outcome.Fallback;

        Show(
            fallback ? "repli" : "refus",
            fallback ? $"{reason} Les instructions pre-ecrites restent disponibles." : reason,
            fallback ? Warn : Bad);

        Changed?.Invoke();
    }

    /// <summary>Appliquer : revalider dans le contexte courant, puis ajouter une seule fois.</summary>
    public void ApplyProposal()
    {
        if (_proposals.Current is null) return;

        var entry = _proposals.Apply(_seed());

        if (entry is null)
        {
            ShowState();
            Refresh();
            Changed?.Invoke();
            return;
        }

        Apply(entry);
    }

    /// <summary>Annuler : la proposition disparait, et les contraintes actives restent ce qu'elles etaient.</summary>
    public void CancelProposal()
    {
        if (_proposals.Current is null && _proposals.Pending is null) return;

        _proposals.Cancel();
        _translation?.Cancel();
        ShowState();
        Changed?.Invoke();
    }

    /// <summary>
    /// Le contexte de la proposition a change sans passer par le panneau — une autre mission, une autre
    /// grille. Ce que le service a traduit pour l'ancien contexte n'est plus propose.
    /// </summary>
    public void ContextChanged()
    {
        if (_proposals is null) return;

        var before = _proposals.State;
        _proposals.Invalidate("Le contexte a change : la proposition precedente ne vaut plus.");
        ShowInvalidation(before);
    }

    public override void _ExitTree()
    {
        _proposals?.Cancel();
        _translation?.Cancel();
    }

    private void ShowInvalidation(ProposalState before)
    {
        if (before == _proposals.State || _proposals.State != ProposalState.Invalidated) return;

        _translation?.Cancel();
        ShowState();
    }

    private void Apply(InstructionEntry entry)
    {
        if (entry.Accepted) _entry.Text = string.Empty;

        UpdateCounter();
        Report(entry);
    }

    private void Untoggle(string id)
    {
        if (!_toggles.TryGetValue(id, out var toggle)) return;

        _updating = true;
        toggle.ButtonPressed = false;
        _updating = false;
    }

    private void Show(string kind, string text, Color color)
    {
        _verdict.Text = text;
        _verdict.AddThemeColorOverride("font_color", color);
        Shown?.Invoke(kind, text);
    }

    /// <summary>La proposition en cours, ou ce qui l'a fait disparaitre.</summary>
    private void ShowState()
    {
        var current = _proposals.Current;
        _proposal.Visible = current is not null;

        switch (_proposals.State)
        {
            case ProposalState.Proposed when current is not null:
                _said.Text = $"Vous : « {current.Utterance} »";
                _meaning.Text = current.Paraphrase;
                _formal.Text = current.Source == InstructionSource.Cache
                    ? $"{current.Constraint}  (deja traduite)"
                    : current.Constraint;
                Show("proposition", $"Proposition — {current.Paraphrase} Appliquer ou annuler ?", Ink);
                break;

            case ProposalState.Cancelled:
                Show("annule", "Proposition annulee : rien n'a ete ajoute.", Faint);
                break;

            case ProposalState.Invalidated:
                Show("invalide", _proposals.LastReason ?? "Proposition retiree.", Faint);
                break;
        }
    }

    /// <summary>Le verdict du dernier essai, puis l'etat courant. Les deux comptent.</summary>
    private void Report(InstructionEntry? entry)
    {
        if (entry is null)
        {
            _verdict.Text = string.Empty;
        }
        else if (!entry.Accepted)
        {
            Show("refus", $"Refuse (portillon {(int)entry.Gate!.Value + 1} — {Named(entry.Gate.Value)}) : {entry.Reason}", Bad);
        }
        else if (entry.Warnings.Count > 0)
        {
            Show("applique", $"Acceptee, avec reserve : {string.Join(" ", entry.Warnings)}", Warn);
        }
        else
        {
            Show("applique", Compact ? "Consigne acceptee." : $"Acceptee : {entry.Constraint}", Good);
        }

        _proposal.Visible = _proposals.Current is not null;
        Refresh();
        Changed?.Invoke();
    }

    private static string Named(InstructionGate gate) => gate switch
    {
        InstructionGate.Grammar => "grammaire",
        InstructionGate.Compilation => "compilation",
        InstructionGate.Satisfiability => "satisfiabilite",
        _ => "conformite",
    };

    /// <summary>Les contraintes actives, chacune avec de quoi la retirer.</summary>
    private void Refresh()
    {
        // Retire avant de liberer : QueueFree est differe a la fin de la frame, et deux rafraichis
        // dans la meme frame afficheraient chaque contrainte en double.
        foreach (var child in _active.GetChildren())
        {
            _active.RemoveChild(child);
            child.QueueFree();
        }

        foreach (var constraint in Instructions!.Active)
        {
            var row = new HBoxContainer();
            row.AddThemeConstantOverride("separation", 6);
            _active.AddChild(row);

            Container content = row;
            if (Compact)
            {
                content = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
                row.AddChild(content);
            }
            var label = new Label
            {
                Text = $"• {constraint.Utterance ?? constraint.Text}",
                SizeFlagsHorizontal = SizeFlags.ExpandFill,
                AutowrapMode = TextServer.AutowrapMode.WordSmart,
            };

            label.AddThemeFontSizeOverride("font_size", Compact ? 15 : 11);
            label.AddThemeColorOverride("font_color", Ink);
            content.AddChild(label);

            if (Compact)
            {
                var formal = new Label { Text = constraint.Text,
                    AutowrapMode = TextServer.AutowrapMode.WordSmart };
                formal.AddThemeFontSizeOverride("font_size", 13);
                formal.AddThemeColorOverride("font_color", Good);
                content.AddChild(formal);
            }

            string text = constraint.Text;

            var drop = new Button { Text = "RETIRER", CustomMinimumSize = new Vector2(74, 24) };
            drop.AddThemeFontSizeOverride("font_size", 10);
            UiSkin.DressRow(drop);
            drop.Pressed += () => Drop(text);
            row.AddChild(drop);
        }

        UpdateCounter();
    }

    /// <summary>
    /// Retirer une contrainte recompile ce qui reste depuis le domaine d'origine, et non depuis le
    /// domaine reecrit : tout retirer rend le jeu bit a bit identique a ce qu'il etait.
    /// </summary>
    private void Drop(string text)
    {
        var before = _proposals.State;
        _proposals.Remove(text);

        foreach (var preset in _presets.Presets)
        {
            if (preset.Constraint.Equals(text, StringComparison.OrdinalIgnoreCase)) Untoggle(preset.Id);
        }

        Report(null);
        ShowInvalidation(before);
    }

    /// <summary>Coche ou decoche une instruction pre-ecrite, comme sa case : pour le pilote headless (scenario E8).</summary>
    public void TogglePreset(string id, bool on)
    {
        if (_toggles.TryGetValue(id, out var toggle)) toggle.ButtonPressed = on;
    }

    private void UpdateCounter()
    {
        if (_counter is null || Instructions is null) return;

        _counter.Text = $"{Instructions.Active.Count}/{_settings.MaxActiveConstraints}";
    }
}
