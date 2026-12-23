# Stage 2 — Shape

**In:** `PROJECT.md` with the sign-off of stage 1. **Out:** one solid per printed part in `parts/`, to look at.
**Closed by:** the person, with their sign-off.

1. First look at what the person gave in `brief/`: the shape looks like their reference, not like whatever is easiest for you.
2. Make the first version of each part with what the person has to decide: the outside, the sizes, where each component
   goes and how it is assembled. No checks yet: do not spend calls on parts they may not want.
3. Each part, **one STEP** (or an STL, if it comes from a mesh) with a single closed solid, **in its print
   orientation**: +Z up, resting on z = 0. That is the orientation that is sliced and from which the layers are worked
   out. The script that generates it, in `cad/`. TALOS does not run your code: it reads the file. With the TALOS app, the
   shell has python3 with CadQuery for that script (no network: nothing is installed); if it does not, say so instead of
   looking for another one.
4. Show it to them next to its reference and say what you have assumed: with images, or in the TALOS desktop app if there
   is already an assembly that names it and its `measure` (the app takes a STEP's mesh from that receipt). With their
   changes, another version. When they say yes, they write in «Sign-offs» the `line_to_add` line from `talos stages .` (stage 2).

Afterwards, when you fix what the receipts say, the solids will change and this stage will go back to `pending` on its
own. It does not hold up stages 3 and 4: you carry on, and the sign-off is asked for again before the report, saying what
has changed from the shape they saw. If the change can be seen at a glance (another proportion, another outline, a screw
where there was none), do not wait: show it to them now.
