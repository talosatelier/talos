"""The electronics of a robot: its boards, its lines and its wires (contracts/electronics)."""
VERSION = "0.1.0"
RULES = 11                                                          # goes up when what is found changes
# Whether the electrical rules look at the design that is opened. Off, not one of them runs, and nothing of theirs is written: they may miss a danger, and an agent
# that reads what is left here would tell it to the person (D-508). The page has the same switch (`app/src/electronics/rules.ts`), and a test asks for the two to agree.
WITH_RULES = False
