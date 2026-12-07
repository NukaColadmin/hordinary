using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Godot;
using Hordinary.Agents;
using Hordinary.AI.Planning.Pddl;
using Hordinary.UI;

namespace Hordinary.Game;

public partial class GameRoot
{
    private string? _instructionReport;
    private readonly List<object> _instructionVerdicts = [];
    private readonly List<object> _instructionPlans = [];
    private readonly List<object> _instructionSubmissions = [];
    private string[] _initialInstructionConstraints = [];
    private long _instructionSubmitTick;

    private static string? InstructionProbeArgument(string name)
    {
        string prefix = $"--{name}=";
        return OS.GetCmdlineUserArgs().FirstOrDefault(arg => arg.StartsWith(prefix, StringComparison.Ordinal))?[prefix.Length..];
    }

    private static string? InstructionProbeReport(string? debrief)
        => debrief is null && OS.IsDebugBuild() && DisplayServer.GetName() == "headless"
            ? InstructionProbeArgument("rapport-instructions")
            : null;

    private static Button ProbeButton(Node parent, string text)
        => parent.FindChildren("*", "Button", recursive: true, owned: false)
            .OfType<Button>().Single(button => button.Text == text);

    private async void RunInstructionProbe(DemoScreen screen, string report)
    {
        _instructionReport = report;
        try
        {
            var panel = (InstructionPanel)screen.FindChild("StrategyInstructions", owned: false);
            _initialInstructionConstraints = panel.Constraints.ToArray();
            var firstVerdict = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
            panel.Shown += (kind, message) =>
            {
                if (kind == "attente") return;
                _instructionVerdicts.Add(new
                {
                    kind,
                    message,
                    visible_at = DateTimeOffset.UtcNow,
                    elapsed_ms = Stopwatch.GetElapsedTime(_instructionSubmitTick).TotalMilliseconds,
                    proposed = panel.Proposal?.Constraint,
                    source = panel.Proposal?.Source.ToString(),
                    active = panel.Constraints.ToArray(),
                });
                firstVerdict.TrySetResult();
            };

            async Task Submit(string sentence)
            {
                firstVerdict = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
                _instructionSubmitTick = Stopwatch.GetTimestamp();
                _instructionSubmissions.Add(new
                {
                    submitted_at = DateTimeOffset.UtcNow,
                    active = panel.Constraints.ToArray(),
                });
                panel.SubmitText(sentence);
                await firstVerdict.Task.WaitAsync(TimeSpan.FromSeconds(25));
            }

            string? utterance = InstructionProbeArgument("consigne-libre");
            string? exercise = InstructionProbeArgument("essai-instructions");
            string decision = InstructionProbeArgument("decision") ?? "attendre";
            if (utterance is not null)
            {
                var submission = Submit(utterance);
                if (exercise == "contexte")
                {
                    await Task.Delay(150);
                    panel.TogglePreset("aucune_vitre_cassee", true);
                }
                await submission;

                if (exercise == "cache")
                {
                    if (panel.Proposal is not null)
                        ProbeButton(panel, "ANNULER").EmitSignal(BaseButton.SignalName.Pressed);
                    await Submit(utterance);
                }
                if (exercise == "contexte") await Task.Delay(1100);
                if (decision == "attendre" && panel.Proposal is not null) await Task.Delay(350);

                if (panel.Proposal is not null && decision != "attendre")
                {
                    string button = decision == "confirmer" ? "APPLIQUER" : "ANNULER";
                    ProbeButton(panel, button).EmitSignal(BaseButton.SignalName.Pressed);
                }
            }

            if (exercise == "predefinie")
                panel.TogglePreset("personne_n_entre_desarme", true);

            ProbeButton(screen, "LANCER LA PRISE").EmitSignal(BaseButton.SignalName.Pressed);
        }
        catch (Exception exception)
        {
            Trace.Error($"[Test instructions] {exception.GetType().Name}");
            GetTree().Quit(1);
        }
    }

    private void WatchInstructionProbe(SurvivorAgent agent, string name)
    {
        if (_instructionReport is null) return;

        agent.Planner.Planned += result =>
        {
            if (_instructionPlans.Count >= 128) return;
            _instructionPlans.Add(new
            {
                agent = name,
                found = result.Found,
                goal = result.Plan?.Goal,
                actions = result.Plan?.Actions.Select(action => action.Name).ToArray(),
            });
        };
    }

    private void FinishInstructionProbe(int seed)
    {
        if (_instructionReport is not { } path || _pddl is null) return;
        _instructionReport = null;

        static string Hash(PddlDomain domain)
        {
            string text = PddlWriter.Render(domain, includeConstraints: true).ReplaceLineEndings("\n");
            return Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(text)));
        }

        File.WriteAllText(path, JsonSerializer.Serialize(new
        {
            seed,
            source_domain = Hash(_pddl),
            mission_domain = Hash(_instructions?.Compiled ?? _pddl),
            submissions = _instructionSubmissions,
            initial = _initialInstructionConstraints,
            verdicts = _instructionVerdicts,
            given_to_mission = _pendingInstructions.ToArray(),
            compiled = _instructions?.Active.Select(constraint => constraint.Text).ToArray() ?? [],
            plans = _instructionPlans,
            mission_outcome = _tracker.Outcome.ToString(),
        }, new JsonSerializerOptions { WriteIndented = true }));
    }
}
