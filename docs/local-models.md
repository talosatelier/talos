# Use a model of your own: NVIDIA Nemotron and others

For whoever runs an open model on this computer, or on a server of their own, and wants TALOS's agents to work with it. The
Nemotron models that TALOS lists, with their sizes, licenses and download commands, are in the app: *Settings → Accounts → NVIDIA
Nemotron*.

> **One Nemotron model has been tried with TALOS: `nemotron-3.5-bolt:e2b`, on Ollama** (27-12-2026, five jobs in the app). It read
> the files of a project and ran a command when asked. Asked to measure a part, it did not call the check; asked to design one, it
> wrote nothing. **The other Nemotron models have not been run.** What is here about them comes from the documentation and the code
> of each program, read on 25-12-2026, and from tests against stand-in servers. Besides that one, only Anthropic's models and
> Qwen3-4B on Ollama have been tried for real. If you try another one, [tell us how it went](#try-it-and-tell-us).

## What a model needs

- **To call tools.** The agent writes files, runs commands and asks for checks with tool calls. A model without them only talks.
- **A context window of about 64,000 tokens**, which is what [Ollama recommends for agents][ollama-context]. In a 4k window not
  even TALOS's own instructions fit: with Qwen3-4B, the first call already took 7,347 tokens. TALOS stops at 85% of the window.

A larger window takes more memory. If it does not fit, lower the window or choose a smaller model.

## Which account to add

*Settings → Accounts → Add account*, and then:

| Your program | Choose | Address |
|---|---|---|
| Ollama | **Ollama** | already set (port 11434) |
| LM Studio | **LM Studio** | already set (port 1234) |
| llama.cpp | **Other compatible server** | `http://localhost:9931` (`8080` up to version 0.6.0) |
| vLLM, TensorRT-LLM, NIM | **Other compatible server** | `http://localhost:8000` |
| SGLang | **Other compatible server** | `http://localhost:30000` |

In *Other compatible server*, under *API*, choose **Messages (Anthropic)**. All five speak it, and it is the only one through
which TALOS gives the model back what it thought. The Nemotron 3 and 3.5 chat templates we read keep that thinking while a job
lasts; with *Chat completions (OpenAI)* the model sees its earlier tool calls without the reasons for them. Leave the key empty
unless you started the server with one. *Check* only asks for the list of models: it cannot see whether tool calls are turned on.

## Ollama

1. Download the model with the command the app gives, for example `ollama pull nemotron-3.5-bolt:e4b`.
2. Raise the window. With less than 24 GiB of graphics memory [the default is 4k][ollama-context]. Use the slider in Ollama's
   settings, or start it with `OLLAMA_CONTEXT_LENGTH=64000 ollama serve`. If it runs as a service, set the variable [in the
   service](https://docs.ollama.com/faq).
3. Add the account and pick the model.

When you launch an agent and the model is not loaded, TALOS asks Ollama to load it, to learn its real window. It can take minutes,
and you can stop it. Below 64,000 tokens it warns you. `ollama ps` shows the window and how much runs on the graphics card.

Tags with `cloud` in their name are **not local**: they [run on Ollama's servers](https://docs.ollama.com/cloud) and need an account there.

## LM Studio

1. Search for the model by the name the app gives, and download it.
2. Load it with a large enough window, in its load settings or with [`lms load <model> --context-length 65536`](https://lmstudio.ai/docs/cli/local-models/load). Do it
   **before** launching the agent: for a model that is not loaded, TALOS cannot know the window, assumes 32,768 tokens and says
   so.
3. Start the server: [`lms server start --port 1234`](https://lmstudio.ai/docs/cli/serve/server-start).
4. Add the account. It needs a key only if you turned on [*Require Authentication*](https://lmstudio.ai/docs/developer/core/authentication).

## llama.cpp

```sh
llama-server -hf ggml-org/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_0 -c 65536
```

Set `-c`: without it, the server [fits the window to your memory](https://github.com/ggml-org/llama.cpp/blob/v1.2.0/tools/server/README.md) and may go down to 4,096. Tool calls and the separation of
the thinking are on by default (`--jinja`, `--reasoning-format auto`). It listens on this computer only.

## vLLM

```sh
vllm serve nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4 --host 127.0.0.1 --max-model-len 65536 \
  --enable-auto-tool-choice --tool-call-parser qwen3_coder --reasoning-parser nemotron_v3
```

- **Keep `--host 127.0.0.1`.** Without it, vLLM [listens on every network of the computer](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/entrypoints/launchers/launcher.py#L428), with no key.
- The model's page has more options, for memory and for your graphics card. Start from its command and check that these are in it.
- The parsers turn what the model writes into tool calls and separate its thinking. They depend on the model:

| Models | `--tool-call-parser` | `--reasoning-parser` |
|---|---|---|
| 3.5 Lightning, 3.5 Super VL, 3 Nano Omni, 3 Ultra, Labs 3 Puzzle | `qwen3_coder` | `nemotron_v3` |
| 3 Nano (4B and 30B), Labs 3 Elastic, Labs Cascade 3 | `qwen3_coder` | `nano_v3`, from a file |
| 3 Super (NVFP4) | `qwen3_coder` | `super_v3`, from a file |
| 3.5 Bolt 74B | `qwen3_coder` | `ultra_v3`, from a file |
| 3.5 Bolt E2B and E4B | `gemma4` | `gemma4` |

**«From a file»:** [vLLM 0.36.0 does not bring that parser](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/reasoning/__init__.py). Download it from the model's own repository, for example
[`nano_v3_reasoning_parser.py`](https://huggingface.co/nvidia/NVIDIA-Nemotron-3-Nano-30B-A3B-NVFP4/blob/main/nano_v3_reasoning_parser.py) (Cascade 3 has it in `scripts/`), and name the file too:
`--reasoning-parser-plugin nano_v3_reasoning_parser.py --reasoning-parser nano_v3`. That file is a program, and vLLM runs it as
you. So does `--trust-remote-code`, which several of those pages ask for, with the code in the repository. Read it first.

## SGLang

```sh
sglang serve --model-path nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4 --context-length 65536 \
  --tool-call-parser qwen3_coder --reasoning-parser nemotron_3
```

The name is `nemotron_3`, not `nemotron_v3`, and there is no file to download. [Without the first parser](https://github.com/sgl-project/sglang/blob/v1.0.1/docs/docs/basic_usage/anthropic_api.mdx) there is no error:
the calls arrive as text. For Bolt E2B and E4B SGLang has `gemma4` in both, but their pages give no recipe for it: not checked. It
[listens on this computer only][sglang-options].

## TensorRT-LLM

```sh
trtllm-serve nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4 --max_seq_len 65536 \
  --tool_parser qwen3_coder --reasoning_parser nemotron-v3
```

Mind the underscores. The Messages API came with [version 1.3](https://github.com/NVIDIA/TensorRT-LLM/blob/v1.3.0/docs/source/release-notes.md). Its model list does not give the window, so TALOS assumes
32,768 tokens whatever you set: do not go below that.

## NIM, on your own machine

NIM is NVIDIA's container with vLLM or SGLang inside. It needs a free Developer Program membership or an AI Enterprise license
([requirements](https://docs.nvidia.com/nim/large-language-models/2.1.8/get-started/prerequisites)), and has [terms of its own](https://docs.nvidia.com/nim/large-language-models/2.1.8/resources/legal). On an image with vLLM, with `LOCAL_NIM_CACHE` set to a folder of yours:

```sh
docker run --gpus=all -v "$LOCAL_NIM_CACHE:/opt/nim/.cache" -p 127.0.0.1:8000:8000 <image> \
  nim-serve --enable-auto-tool-choice --tool-call-parser qwen3_coder --reasoning-parser nemotron_v3
```

- The images are in the [support matrix](https://docs.nvidia.com/nim/large-language-models/2.1.8/reference/support-matrix). If yours has SGLang, take out `--enable-auto-tool-choice` and use SGLang's names, as
  above ([how NIM turns on tool calls](https://docs.nvidia.com/nim/large-language-models/2.1.8/advanced-use-cases/tool-calling-and-mcp)).
- Keep `127.0.0.1:` in `-p`. Without it, [Docker opens the port to the outside](https://docs.docker.com/engine/network/port-publishing/), and NIM does not check any key. Before Docker
  28, computers on your local network can reach it even so.
- Pass the options after `nim-serve`, as here. `NIM_PASSTHROUGH_ARGS` [replaces what the image brings](https://docs.nvidia.com/nim/large-language-models/2.1.8/reference/advanced-configuration), and some images need
  it.

## The model is on another computer

Over `http`, TALOS only talks to this computer. Do not open the server's port to your network or to the internet: make the server
show up here instead. None of these three ways has been tried with TALOS.

- **An ssh tunnel**, for any of them: `ssh -N -L 8000:127.0.0.1:8000 you@the-other-computer`. Leave it running, and use
  `http://localhost:8000` in TALOS. The [first number](https://man.openbsd.org/ssh#L) is the port on this computer; change it if it is taken. For Ollama,
  `-L 11435:127.0.0.1:11434`, and in the Ollama account the address `http://localhost:11435`.
- **[LM Link](https://lmstudio.ai/docs/integrations/lmlink)**, if both computers have LM Studio: the models of the other one show up in the LM Studio of this one. Use the LM
  Studio account as usual.
- **`https`**, if the server already has an address with a certificate from a public authority. It goes in *Other compatible
  server*. A self-signed certificate will not do in the packaged app: Electron ignores `NODE_EXTRA_CA_CERTS` [when the
  `nodeOptions` fuse is off](https://www.electronjs.org/docs/latest/api/environment-variables), and [TALOS turns it off](../app/paquete/configuracion.mjs).

## When something goes wrong

| What TALOS says | What to do |
|---|---|
| The server isn't separating the tool calls: one arrived as text | Start it with its tool parser. TALOS never carries out a call read from the text |
| The server isn't separating the thinking from the answer | Start it with its reasoning parser. TALOS takes the thinking out when it is sure, and otherwise leaves the text as it came |
| 400, `"auto" tool choice requires --enable-auto-tool-choice…` | It is vLLM: add that option and `--tool-call-parser`. *Check* cannot see it |
| The server is still loading the model | Wait: TALOS does, for up to 30 minutes, and you can stop it. After that, look at the server's own log |
| Minutes without starting to reply | It gives the server 300 s, and asks once more. The model may be running from main memory: use a smaller one, or a smaller window |
| The window is too small, or it is at 85% | Raise it in the server, not in TALOS, and launch another agent |
| It's unknown how many tokens this model works with | The server does not say its window, and TALOS assumes 32,768. Use a shorter message, or a server that says it |
| The server doesn't take an answer of up to … tokens | It limits the length of the answers. TALOS goes on with shorter ones; if they come out cut, raise the limit in the server |
| The server works with … tokens, fewer than … | It states one window and takes another: SGLang does it when the graphics card does not hold it all. TALOS goes on with the smaller one. To raise it, give the server more memory or a smaller model |
| The server doesn't accept this account's key | It answered 401 or 403 while loading the model. Check the key the server was started with |
| Your message wasn't sent, or it isn't known whether the agent read it | The agent was stopped before it started, or just as it did. Write it again |
| The model didn't reply: it thought without replying | Ask again. See `force_nonempty_content`, below |

## Known gaps

- **Nemotron 3 Ultra on SGLang.** With tools, [its page](https://huggingface.co/nvidia/NVIDIA-Nemotron-3-Ultra-550B-A55B-NVFP4) requires `enable_thinking` and `force_nonempty_content` in every chat
  completions request. TALOS does not send them. SGLang can [set them for all requests][sglang-options], Messages included, with
  `--default-chat-template-kwargs '{"enable_thinking": true, "force_nonempty_content": true}'`: not tried.
- **Other models for coding agents.** The pages of 3.5 Lightning, 3 Super and Labs 3 Puzzle also ask for `force_nonempty_content`.
  Without it, an answer can come back empty when the model only thinks.
- **Nemotron Cascade 2 on vLLM.** Its page asks for the `nano_v3` parser and does not say where to get it, so the app gives no command.
- **Nemotron 3 Ultra on vLLM.** It needs several graphics cards at once: the app gives no command, and sends you to the model's page.
- **Nemotron Labs Dory 2.0** is not in the app's list. Until vLLM and llama.cpp include it, [its page](https://huggingface.co/nvidia/NVIDIA-Nemotron-Labs-Dory2.0-4B-GGUF) has you build them from
  separate branches.

## Licenses

Using a model already means accepting its license. The app says which one each model has; read it before you start:
[OpenMDW-1.1](https://openmdw.ai/license/1-1/), [NVIDIA Nemotron Open Model License](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-nemotron-open-model-license/), [NVIDIA Open Model License](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/) and [NVIDIA Open Model Agreement](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-agreement/).
This is a description, not legal advice.

## Try it and tell us

Give the agent a small job with a known answer, in a new project:

> Make a plate of 60 × 40 × 5 mm with two through holes 5 mm in diameter, centred, 40 mm apart. Save it as a STEP file and check
> it with `measure`.

The receipt has to give 11,803.65 mm³ and a box of 60 × 40 × 5 mm. Its verdict is *to review*, and that is right: without slicing
the part there is no mass.

Then [open an issue](https://github.com/talosatelier/talos/issues/new/choose), also if it went well (there is no form for that yet: use *Bug report*, area *Agent engine, providers or
sandbox*), with:

- the model, its format (Q4_K_M, NVFP4…) and where you got it;
- the program, its version and the whole command you started it with;
- the window TALOS showed, your graphics card and its memory, and the version or commit of TALOS;
- what happened: whether it called the tools, whether it wrote the part, the receipt and what TALOS said.

**Do not paste keys**, and take your name and your folders out of the logs.

---

NVIDIA and Nemotron are trademarks of NVIDIA Corporation. TALOS is not affiliated with or endorsed by NVIDIA.

[ollama-context]: https://docs.ollama.com/context-length
[sglang-options]: https://github.com/sgl-project/sglang/blob/v1.0.1/docs/docs/advanced_features/server_arguments.mdx
