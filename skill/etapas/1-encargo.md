# Stage 1 — Brief

**In:** what the person asks for and the files they give. **Out:** `PROYECTO.md` filled in up to «Vales». **Closed by:**
the person, with their sign-off.

1. Fill in each `<rellenar: …>` («fill in») of `PROYECTO.md` with what the person has said, with its unit and its date.
   What they have not said, you ask; if you put it in yourself to be able to carry on, it carries «assumed» in
   front. Do not make up measurements or loads.
2. What the commands are going to need, so that it comes from the brief and not from your head: which parts are printed
   and what each one holds; each bought component; the joints with their axis and their limits; minimum clearances with
   a name; the loads (how much, where, in which pose), which way gravity pulls and which body is the base; screws that may
   be used.
3. The files the person gives, in the project folder, and they are not changed:
   - **The datasheet of each bought component**, in `fichas/`. You are given it. Do not change it: its dimensions carry their source.
   - **The slicer's 3MF project**, at the root. You are given it. Printer, material and settings come from it. It is never modified.
   - Photos, sketches or reference sheets, in `encargo/`.
   If one is missing, ask for it: without a datasheet there is no `encaja`, and without a 3MF there is no `se_imprime`.
4. The rules, thresholds and safety factors are the defaults unless the person asks for others: then they go here, written down.
5. Show them the brief. If they accept it, the person writes in «Vales» the `apunta` line from `talos etapas .` (stage 1).

The sign-off covers the text up to «Vales», the files it names, `fichas/` and `encargo/` with their subfolders (up to
256 MiB in all and 1000 files in each; a large video, somewhere else), the `.3mf` files at the root and the datasheets the
assembly names. If any of that changes afterwards, the stage goes back to `pendiente`: stop and show the change before you
carry on designing.
