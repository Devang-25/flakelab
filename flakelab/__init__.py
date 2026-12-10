"""FlakeLab -- the engine behind the BrowserStack Day Toronto 2026 talk.

Four subsystems, each independently measurable:

    dom / locator / heal   self-healing locators, scored against a real DOM
    triage                 failure classification by root cause, then clustering
    mutation               AST mutation testing -- does a suite catch bugs?
    guardrails             the CI policy that decides what a heal is allowed to do

The claim the whole repo exists to support: self-healing is a classifier, and a
classifier's false-positive rate is a bug-escape rate. Anyone can show you their
heal rate. Ask for their false-heal rate on real regressions.
"""

__version__ = "1.0.0"
