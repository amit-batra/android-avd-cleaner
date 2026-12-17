"""Interactive questionary wizard implementing the four-step flow.

Navigation model: the wizard keeps a `step` index (1..4) and a `home` menu. After
each non-terminal step the user is offered Continue / Back / Home, and the Home
menu lets them jump to any step directly -- so selection can be edited freely in
either direction. Step 4 is terminal (it performs the cleanup and reports).

questionary 2.1.1 is synchronous: every prompt returns its value from `.ask()`
(list for checkbox, bool for confirm, the chosen label for select), and `None`
on Ctrl-C. There is no async wrapper.
"""

from __future__ import annotations

import questionary
from prompt_toolkit.styles import Style
from questionary.prompts.common import Separator

from cleanup import perform, print_report
from discovery import AVD, human_size

GROUP_ORDER = ("Overlays", "Snapshots", "Runtime markers")

# A single shared style so the wizard reads like one app rather than a stack of
# unrelated prompts. Must be a `Style` object (a bare list is forwarded into the
# merged style set and the renderer then chokes on its missing
# `invalidation_hash`), and every class name must match prompt_toolkit's
# `^[a-z0-9.\s_-]*$` rule — bare lowercase, no `class:` prefix, no uppercase. The
# token names below are the ones questionary's checkbox/InquirerControl actually
# emit; unemitted tokens (e.g. the old `highlight`/`footer`/`header`) are no-ops.
STYLE = Style(
    [
        ("highlighted", "fg:#ffffff bg:#3b78ff"),
        ("selected", "fg:#3b78ff"),
        ("pointer", "fg:#3b78ff bold"),
        ("question", "fg:#e8e8e8 bold"),
        ("answer", "fg:#8bd3ff"),
        ("instruction", "fg:#888888"),
        ("qmark", "fg:#3b78ff bold"),
    ]
)


def avd_label(avd: AVD) -> str:
    """The checkbox label shown for an AVD in step 1. Exposed so tests can build
    the exact strings the wizard emits without duplicating this format."""
    marker = " [running]" if avd.running else ""
    target = f"  API {avd.target}" if avd.target else ""
    return f"{avd.name}{marker}{target}   —   {human_size(avd.size)}"


def part_label(avd: AVD, key: str) -> str:
    """The checkbox label shown for a single cleanable part in step 2."""
    part = next(p for p in avd.parts if p.key == key)
    return f"    {part.label:<28} {human_size(part.size)}  [{part.note}]"


class Wizard:
    def __init__(self, avds: list[AVD]):
        self.avds = avds
        by_name = {a.name: a for a in avds}
        self.by_name = by_name
        self.step = 1
        # Which AVDs are in scope (step 1) and which parts per AVD are selected (step 2).
        self.selected_avds: set[str] = set()
        self.part_selections: dict[str, set[str]] = {}
        self._running_confirmed: set[str] = set()

    # -- rendering helpers --------------------------------------------------

    def _header(self, title: str, subtitle: str = "") -> str:
        bar = "─" * 64
        return f"\n\n{bar}\n{title}\n{bar}\n{subtitle}\n"

    def _summary(self) -> str:
        lines = []
        for name in sorted(self.selected_avds, key=lambda n: self.by_name[n].name):
            avd = self.by_name[name]
            parts = self.part_selections.get(name, set())
            if not parts:
                lines.append(f"  • {name}: (no parts selected — nothing to clean)")
                continue
            freed = avd.selected_size(parts)
            after = avd.size - freed
            lines.append(f"  • {name}   {human_size(avd.size)} -> {human_size(after)} "
                         f"(free {human_size(freed)})")
            for group in GROUP_ORDER:
                keys = [p.key for p in avd.parts
                        if p.group == group and p.removable and p.key in parts]
                if not keys:
                    continue
                group_bytes = sum(p.size for p in avd.parts
                                  if p.group == group and p.key in parts and p.exists)
                lines.append(f"      {group}: {', '.join(k for k in keys)} "
                             f"({human_size(group_bytes)})")
        return "\n".join(lines)

    # -- steps --------------------------------------------------------------

    def step_select_avds(self) -> None:
        print(self._header("Step 1 / 4 — Select AVDs to clean",
                           "Toggle AVDs with space or click. Running AVDs are flagged."))
        if not self.avds:
            print("  No AVDs found. Nothing to clean.")
            self.step = 4
            return

        name_by_label = {avd_label(a): a.name for a in self.avds}
        ordered = sorted(self.avds, key=lambda a: a.name)
        # Preserve the user's prior selection when they navigate back.
        initial = [name_by_label[avd_label(self.by_name[n])]
                   for n in sorted(self.selected_avds, key=lambda n: self.by_name[n].name)
                   if n in name_by_label]

        chosen = questionary.checkbox(
            "Which AVDs do you want to clean up?",
            choices=[avd_label(a) for a in ordered],
            style=STYLE,
            instruction="(space = toggle, a = all/none, i = invert, enter = confirm)",
            initial_choice=initial or None,
        ).ask()

        if chosen is None:  # Ctrl-C
            raise KeyboardInterrupt()
        self.selected_avds = {name_by_label[c] for c in chosen}
        # Drop any part selections for AVDs no longer in scope.
        self.part_selections = {n: s for n, s in self.part_selections.items()
                                if n in self.selected_avds}

    def step_select_parts(self) -> None:
        print(self._header("Step 2 / 4 — What to clean, per AVD",
                           "Overlays/Snapshots/Runtime hold the *state*; "
                           "the AVD definition is always kept."))

        ordered = sorted(self.selected_avds, key=lambda n: self.by_name[n].name)
        if not ordered:
            print("  No AVDs selected. Go back to Step 1, or continue to confirm nothing.")
            self.step = 3
            return

        for name in ordered:
            avd = self.by_name[name]
            removable = [p for p in avd.parts if p.removable]
            existing = [p for p in removable if p.exists]
            print(f"\n{avd.name}  ({human_size(avd.size)} total)"
                  + ("  [RUNNING — cleaning forces a restart]" if avd.running else ""))

            if not existing:
                print("    Nothing removable on disk — skipping.")
                self.part_selections[name] = set()
                continue

            grouped = []
            for group in GROUP_ORDER:
                parts = [p for p in existing if p.group == group]
                if not parts:
                    continue
                grouped.append((group, parts))

            label_to_key: dict[str, str] = {}
            choices: list = []
            for group, parts in grouped:
                # A questionary Separator: rendered as a divider but skipped by the
                # pointer and the a/i bindings, so the header is not selectable.
                choices.append(Separator(f"── {group} ──"))
                for p in parts:
                    label = part_label(avd, p.key)
                    label_to_key[label] = p.key
                    choices.append(label)

            prior = self.part_selections.get(name, set())
            initial = [c for c in choices if c in label_to_key and label_to_key[c] in prior]

            picked = questionary.checkbox(
                f"  Parts to remove for {avd.name}:",
                choices=choices,
                style=STYLE,
                instruction="(space = toggle, a = all/none, i = invert, enter = confirm)",
                initial_choice=initial or None,
            ).ask()

            if picked is None:
                raise KeyboardInterrupt()
            # Separator objects carry no key, so they are ignored here.
            keys = {label_to_key[c] for c in picked if c in label_to_key}
            self.part_selections[name] = keys

    def step_confirm(self) -> bool:
        print(self._header("Step 3 / 4 — Confirm cleanup",
                           "Review what will be deleted. Nothing is removed yet."))
        print(self._summary())
        print()

        # Flag any running AVD the user is about to clean.
        running_in_scope = [n for n in sorted(self.selected_avds)
                            if self.by_name[n].running and n not in self._running_confirmed]

        if running_in_scope:
            names = ", ".join(running_in_scope)
            ok = questionary.confirm(
                f"  {names} is/are running. Cleaning will be refused for a live AVD "
                f"unless you confirm you accept a forced restart.",
                default=False, style=STYLE,
            ).ask()
            if ok is None:
                raise KeyboardInterrupt()
            if not ok:
                print("  Running AVDs excluded from this run.")
                for n in running_in_scope:
                    self.selected_avds.discard(n)
                    self.part_selections.pop(n, None)
            else:
                self._running_confirmed.update(running_in_scope)

        proceed = questionary.confirm(
            "  Proceed to clean up the selected parts now?",
            default=False, style=STYLE,
        ).ask()
        if proceed is None:
            raise KeyboardInterrupt()
        return proceed

    def step_execute(self) -> None:
        # Filter out running AVDs that were never confirmed, as a final guard.
        targets: dict[str, set[str]] = {}
        for name, keys in self.part_selections.items():
            avd = self.by_name[name]
            if avd.running and name not in self._running_confirmed:
                continue
            if keys:
                targets[name] = keys

        if not targets:
            print(self._header("Step 4 / 4 — Cleanup",
                               "No parts selected, or running AVDs were excluded."))
            print("  Nothing to do.")
            return

        print(self._header("Step 4 / 4 — Cleaning up",
                           "Removing selected parts. This cannot be undone."))
        avds_to_clean = [self.by_name[n] for n in targets]
        results = perform(avds_to_clean, targets)
        print_report(results)

    # -- navigation ---------------------------------------------------------

    def _navigate(self, from_step: int) -> int:
        """Return the next step index after a non-terminal step."""
        steps = ["1. Select AVDs", "2. Select parts", "3. Confirm", "4. Execute"]
        next_idx = min(from_step + 1, 4)
        prev_idx = max(from_step - 1, 1)

        while True:
            choice = questionary.select(
                f"  Where next?  (you are on step {from_step}: {steps[from_step - 1]})",
                choices=[
                    {"name": "Continue →", "value": f"continue:{next_idx}"},
                    {"name": "Back", "value": f"back:{prev_idx}"},
                    {"name": "Home menu", "value": "home"},
                ],
                style=STYLE,
            ).ask()
            if choice is None:
                raise KeyboardInterrupt()

            tag, _, payload = choice.partition(":")
            if tag == "continue":
                return int(payload)
            if tag == "back":
                return int(payload)
            if tag == "home":
                target = self._home_menu(from_step)
                if target is not None:
                    return target
            # Home + cancel just re-asks.

    def _home_menu(self, from_step: int) -> int | None:
        target = questionary.select(
            "  Jump to step (or cancel back to current):",
            choices=[
                "1. Select AVDs",
                "2. Select parts",
                "3. Confirm",
                "4. Execute",
                "Cancel (stay here)",
            ],
            style=STYLE,
        ).ask()
        if target is None:
            raise KeyboardInterrupt()
        if target.startswith("Cancel"):
            return None
        return int(target.split(".")[0])

    def run(self) -> None:
        print(self._header("Android AVD Cleaner",
                           f"{len(self.avds)} AVD(s) found. "
                           "Ctrl-C cancels the whole run."))
        while True:
            if self.step == 1:
                self.step_select_avds()
                if self.step == 4:  # no AVDs found
                    break
                self.step = self._navigate(1)
            elif self.step == 2:
                self.step_select_parts()
                self.step = self._navigate(2)
            elif self.step == 3:
                proceed = self.step_confirm()
                if not proceed:
                    self.step = self._navigate(3)
                    continue
                self.step = 4
            else:
                self.step_execute()
                break
