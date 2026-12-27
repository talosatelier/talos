# What is not built or tested yet

TALOS is a **beta**. Before you try it:

- **Providers.** The engine has a list of 14: Anthropic, OpenAI, DeepSeek, OpenRouter, Z.ai (GLM), MiniMax, Qwen, Kimi,
  Mistral, Google Gemini, xAI, local models through **Ollama** or **LM Studio**, and any compatible server. Only
  **Anthropic** and **Ollama** have been tried with a real model. The others are set up from their public
  documentation (endpoints, models, prices) and are **untested**.
- **Accounts.** *Settings → Accounts* checks a key before saving it (with a call that costs nothing, where the provider
  has one) and stores it encrypted, never in plain text; it also lists the models Ollama and LM Studio have. Real
  accounts have been added and used only with Anthropic and Ollama; the other providers, only with stand-in servers.
  Only the Anthropic and DeepSeek models have a price in TALOS's list: with the others there is no spending
  limit, only a turn limit.
- **Hooks: Coming soon.** Agents in this version do not run hooks.
- **Voice: Coming soon.** Notes and messages are typed; dictation is not built.
- **Also Coming soon:** the *Extended* mode (choose material, manufacturing and checks before starting), viewing or
  editing the code of each part, the style of the checks column, and simulations other than stress (fluids, heat, motion
  and vibration).
- **Languages.** The app's interface is in English and Spanish: choose in *Settings → Appearance* (until you choose, it
  follows the system). The terminal, the receipts and the names in the files are in English only.
- **Packages.** Linux x86_64 only; not signed and no automatic updates. Tested on Ubuntu 22.04 and 24.04 (official
  images in virtual machines, with the Ubuntu Desktop packages and a virtual display: not a real desktop session, and no
  graphics card): they install, the app opens, `talos setup` sets up its Python and Bambu Studio, the five checks run on
  the example, the app makes a machining plan with its G-code, the example is exported as MJCF, and they uninstall. Agents
  have not been tried on those machines with this version; with `v0.1.0-beta`, the agent's sandbox reached TALOS's own
  commands and that Python there, without a real model.
- **Simulations are demos.** Stress fields are shown to help you look, never as proof. The proof is the receipt.
- **Machining plans have only been simulated.** The simulation sees the material, the tool and what holds the part, not
  forces: bending, vibration or a part that slips are not in it. Start slowly, over the block first, with a hand on the
  emergency stop. TALOS sends nothing to the machine. 3 axes only. Speeds and feeds are the starting values that
  makers publish, some of them read in the copy of a distributor. The power of the Sienci machines and the lengths of
  the starter tools come from no data sheet: they are supposed, and marked so in the app.
- **Electronics is only drawn.** TALOS does not check the design of the boards and wires: it says neither that it is right nor
  that it is dangerous. Nobody has built the example, and some of its figures are *assumed*, and marked so. *Thermal* and
  *Firmware*: *Coming soon*.
- **Strength is calculated, not confirmed by breaking parts.** With the material figures TALOS brings, `holds` says
  *to check* at best, not *pass*.

More detail in [`app/README.md`](../app/README.md) and [`DECISIONS.md`](../DECISIONS.md).

## What the video shows, and what is real

| In the video | In the app today |
|---|---|
| Photos with a note on each, sent with the task | **Yes** |
| Turning the idea into reference drawings | No |
| *The parts to buy, picked for you* (components sheet, shopping list) | No: a design sketch |
| One agent per part, five working at once | **Partly**: agents work on the project, two at a time |
| The whole robot in 3D, exploded view | **Yes** |
| *It assembles. Verified.* | **Yes**: the `fits` check |
| *It holds* (stress field on the part) | **Partly**: `holds` is a check; the painted stress field is a demo, never proof |
| *Ready to train*: NVIDIA Isaac Lab, Newton and MuJoCo scenes | **Partly**: TALOS exports the robot for them, but does not open them or train; the scenes were rendered for the video |
| Catalog with bill of materials and assembly steps | No: a design sketch |
| Accounts from several providers, local models | **Partly**: the accounts screen is in; agents have run for real only with Anthropic and Ollama |
| Voice notes | **Partly**: typed notes yes, voice *Coming soon* |
