# What is new

## 0.3.0

What `v0.3.0-beta` has and `v0.2.0-beta` did not ([coming from it](install.md#coming-from-v020-beta)):

- **NVIDIA Nemotron, and models on a server of your own.** *Settings → Accounts* lists 14 **NVIDIA Nemotron** models with
  what each one asks for and how to get it. An account can now use NVIDIA NIM, TensorRT-LLM, vLLM, SGLang or llama.cpp. TALOS
  works with the context window the server states (TensorRT-LLM states none: 32,768 tokens are assumed, and it says so),
  waits while llama.cpp or Ollama loads the model, and tells you when the server is not separating tool calls or thinking.
  All of it is prepared from their documentation and tested with stand-in servers: **no Nemotron model had been run with
  TALOS when this version came out**. One small model has been tried since. If you have one, the [guide to local models](local-models.md) says how to set it up and how to tell us how it
  went.
- **Electronics.** *Electronics*, in the left column: the boards, motors, battery and wires of a robot, seen through its parts in
  3D, and the same design as a schematic with the pins of each board and chip. Choose a board, a pin or a wire in one view and
  it lights up in the others, with where each of its figures comes from: a document of its maker, or *assumed*. It opens an
  example, a biped with ten FOC motors, and the designs that an agent leaves in the `electronics` folder of your project
  ([format](../contracts/electronics/README.md)), with a library of 17 parts or your own.
  **TALOS only draws the design: it does not say whether it is right or dangerous, and the page says so on top.** Before you
  connect a battery, test the wiring with a multimeter and have someone who knows electronics look at it. Nobody has built the
  example. The electrical checks, and the thermal and firmware views, are not ready yet.
- **Fixes.** What you write to an agent before it has started is no longer lost without a word if you stop it then: TALOS says
  it was not sent, or that it is not known whether the agent read it, if you stopped it just as it started. And `prints` (0.7.1) no longer
  says that a narrow face lacks its skin when it is whole.

## 0.2.0

What `v0.2.0-beta` has and `v0.1.0-beta` did not:

- **Machining** and **Export**, both described in [what TALOS does](features.md). *Machining* says that nothing it writes has been cut on a real machine
  yet, and marks what is supposed of each reference machine and tool. It drills blind holes drawn with a flat bottom,
  finishes round floors, such as a bowl's, and offers to cut from a sheet, with tabs, a round part that a vise cannot hold.
  Its LinuxCNC files raise the tool after each change, and a plan that would take too much memory stops and says so.
- **Bigger robots.** `simulate` goes through a robot with 15 motors, and the receipt of `holds` for one stays within its
  size limit. That `holds` calculation still takes longer than a job is given: check it by parts, one assembly per leg.
- **Stricter checks.** `fits` now looks at the head of each screw against the bought components it holds and the printed
  part it threads into, and the volume of parts with free-form faces is right. A design that passed before can fail now.
- **Everything in English:** commands, fields, codes and files. In `v0.1.0-beta` they were in Spanish, and a project from
  then [needs converting](install.md#coming-from-v010-beta).
- **Agents easier to read.** What an agent writes is shown with its format (bold, code, lists, tables), its permissions say
  in words what it wants to do, and the long explanations under the box are behind an ⓘ.
- **Fixes.** The packaged app no longer asks Google for the spellchecker's dictionary, and the 3D viewer comes back by
  itself when the graphics process restarts. Machining and export no longer fail when your
  computer has other versions of the Python 3.10 libraries they use, in `~/.local` or in `PYTHONPATH`, which ROS sets; the
  simulations start the same way now.
