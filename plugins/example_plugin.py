"""Example plugin: shows how to add a check without editing the core.

Drop a file like this into ``plugins/`` (or any directory passed with ``--plugins`` or listed
under ``"plugins"`` in the preferences file). Importing the module registers its checks.

This example is registered with ``enabled_by_default=False`` so it never changes anyone's
results by accident. Turn it on in the preferences file:

    {"checks": {"example.placeholder_text": {"enabled": true}}}

Other things a plugin can do:

* Swap a built-in check: ``@register_check("spelling.typo", replace=True)`` with your own function.
* Change or drop findings from any check: ``@register_finding_hook`` (see the bottom of the file).
"""
import re

from savant_spotcheck.engine import Finding, register_check, register_finding_hook

PLACEHOLDER = re.compile(r"\b(tbd|todo|fixme|xxx|test|lorem|untitled|new item)\b", re.I)


@register_check("example.placeholder_text", default_severity="P1", group="safe_text",
                title="Leftover placeholder wording in a user-facing label",
                enabled_by_default=False)
def placeholder_text(model, ctx):
    """Flag labels that still contain working text such as TBD or TODO."""
    for label in model.labels:
        if label.user_facing and PLACEHOLDER.search(label.text):
            yield Finding(
                check="example.placeholder_text",
                location_file=label.file,
                location_path=label.path,
                current=label.text,
                user_facing=True,
                note="Looks like working text that was never replaced.",
            )


# A finding hook runs on every finding after ranking. Return the finding (changed or not),
# or None to drop it. Uncomment to try it:
#
# @register_finding_hook
# def keep_theater_findings_p1(finding, ctx):
#     if "Theater" in finding.current:
#         finding.severity = "P1"
#     return finding
