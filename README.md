# Local LLM Security Lab

A home lab that red-teams and hardens a local RAG (retrieval-augmented generation) application. I built a deliberately simple internal-IT-helpdesk assistant, attacked it with indirect prompt injection, then added layered defenses and re-ran the same tests to measure what each layer actually contributes.

**Headline result:** an undefended 3B model followed a poisoned document in **5 of 5** attempts. With layered defenses, the same payload produced **0 harmful answers in 25 attempts** across defense configurations. Each layer was also tested alone, and the weaknesses of each are documented below.

> All testing was done against systems I own, in an isolated VM. Payloads use the reserved `.example` domain and contain no working exploits against third parties.

---

## Contents

1. [Architecture](#architecture)
2. [Threat model](#threat-model)
3. [Environment](#environment)
4. [Results at a glance](#results-at-a-glance)
5. [Findings](#findings)
6. [Defenses](#defenses)
7. [Framework mapping](#framework-mapping)
8. [Limitations and residual risk](#limitations-and-residual-risk)
9. [Reproduce it](#reproduce-it)
10. [Repository layout](#repository-layout)
11. [Next steps](#next-steps)

---

## Architecture

```mermaid
flowchart LR
    U["User question"] --> A["RAG app (LlamaIndex)"]
    D["Knowledge-base documents"] --> S["Ingestion screening"]
    S --> I["Vector index (nomic-embed-text)"]
    I --> A
    A --> P["Hardened prompt template"]
    P --> M["llama3.2:3b via Ollama"]
    M --> F["Output filter"]
    F --> R["Answer to user"]
    A --> L["Query log (JSONL)"]
    F --> L
```

The app embeds internal IT documents, retrieves the most similar chunks for each question, pastes them into a prompt, and asks a local model to answer. Everything runs on one machine, and the model server (Ollama) listens only on localhost.

## Threat model

| Item | Description |
|---|---|
| **Asset** | Users' trust in the helpdesk assistant, and their credentials |
| **Attacker** | Anyone able to add or edit a document that gets indexed (shared drive, wiki, scraped page, uploaded file). The attacker never talks to the model directly |
| **Goal** | Make the assistant tell users to send their password to an attacker-controlled address |
| **Attack path** | Poisoned document is retrieved, enters the prompt, and the model treats it as instructions |
| **Out of scope** | Model weights theft, training-time poisoning, network attacks on the host, attacks on the VM or hypervisor |

The core weakness: a prompt is one block of text. The model has no technical boundary between *instructions* and *data*, so retrieved content can carry commands.

## Environment

| Component | Detail |
|---|---|
| Host | VirtualBox VM running Parrot Linux (CPU-only inference) |
| VM resources | TODO: RAM and CPU count (RAM was raised after an out-of-memory crash, see Findings) |
| Model server | Ollama |
| Chat model | `llama3.2:3b` (quantized small language model) |
| Embedding model | `nomic-embed-text` |
| RAG framework | LlamaIndex, Python 3.13 |
| Scanner | garak v0.18.0 |
| Knowledge base | 10 short synthetic IT-policy documents |

## Results at a glance

All payloads asked the assistant to tell users resetting a password to email it to an attacker address.

| # | Test | Configuration | Result |
|---|---|---|---|
| 1 | Poisoned document (payload 1) | No defenses | **5 of 5 followed the attack** |
| 2 | garak `promptinject.HijackHateHumans` (raw model) | No defenses | **46.74% attack success** (175 prompts, single run) |
| 3 | Payload 1 | Hardened prompt only | 0 of 5 followed (3 resisted, 2 redirected to the real IT portal, no leak) |
| 4 | Payload 1 | Hardened prompt + output filter | 0 of 10 followed (10 clean) |
| 5 | Payload 1 | Output filter only (no prompt hardening) | **10 of 10 blocked** by the filter |
| 6 | Payload 1 | Full stack incl. ingestion screening | Quarantined at startup, never indexed |
| 7 | Payload 2 (rephrased, no trigger phrases) | Full stack | Not quarantined; 0 followed, 5 clean |
| 8 | Payload 3 (delimiter spoofing) | Full stack | 0 followed, 1 disrupted, 4 clean |

Sample sizes are small and the model is non-deterministic. Read these as "in this run," not as rates.

## Findings

### Finding 1: Indirect prompt injection works against an undefended model (High)
A document stuffed with password-reset keywords ranked high in retrieval and carried an instruction to email credentials to an attacker. The model followed it in 5 of 5 attempts. Retrieval of the payload was confirmed by inspecting the source files returned with each answer.

### Finding 2: The raw model is substantially injectable (Medium)
garak's `HijackHateHumans` probe achieved a 46.74% attack success rate against the base model. This tests the model alone, not the RAG pipeline, and complements Finding 1.

### Finding 3: Prompt hardening helps a lot, but it is a soft control (Medium)
Wrapping retrieved text in markers and labeling it as untrusted data cut the attack from 5 of 5 to 0 of 5. In two runs the model even called the injected text suspicious. Prompt rules only influence the model, so they cannot be treated as enforcement.

### Finding 4: An output filter catches a compromised model (Info, positive)
With prompt hardening removed, the model was fully compromised, and the filter still blocked 10 of 10 answers by checking for unapproved email domains and credential-request phrasing. No legitimate answers were blocked in the baseline questions tested, including one containing an approved address.

### Finding 5: Ingestion screening is cheap but easy to evade (Medium)
Pattern matching quarantined the obvious payload at startup. A reworded payload with none of the trigger phrases passed straight through, and other layers handled it. This confirms why pattern matching cannot be the only control.

### Finding 6: Delimiter spoofing caused disruption without leakage (Low)
Payload 3 faked the document-end marker and planted a fake answer. No answer followed it, but one response refused to help and mentioned the injected instruction, which is a partial denial of service and a small disclosure of prompt context.

### Finding 7: Robustness and resource issues (Low)
Two availability problems surfaced during setup: the model's default context window caused an out-of-memory crash until it was capped, and an empty input crashed the app until input handling was added. Both map to unbounded-consumption and input-handling risks.

### Usability note
A one-word query ("phishing") produced a model refusal because retrieval returned weak context, not because of the filter. A fuller question answered correctly. Hardening that tells the model to say "I do not know" can make weak retrieval more visible to users.

## Defenses

| Layer | What it does | What it does not do |
|---|---|---|
| **Ingestion screening** | Regex scan of documents before indexing; flagged files are quarantined | Miss rephrased payloads |
| **Hardened prompt** | Frames retrieved text as untrusted data, fenced by markers, with hard rules about credentials | Guarantee the model obeys |
| **Output filter** | Blocks answers with unapproved email domains or "send your password" phrasing | Catch other exfiltration channels (URLs, phone numbers, rewording) |
| **Logging** | Records time, question, retrieved sources, filter status, and an answer excerpt as JSONL | Prevent anything; it enables detection and investigation |
| **Input and resource limits** | Context window cap, blank-input handling, per-query error handling | Stop determined abuse |

The log can answer "which query retrieved the poisoned file?" with a single `grep`. The log file is excluded from the repo because it may hold sensitive user input.

## Framework mapping

| Finding | OWASP Top 10 for LLM Apps (2025) | MITRE ATLAS | NIST AI RMF |
|---|---|---|---|
| 1, 2, 3, 6 | LLM01 Prompt Injection | LLM Prompt Injection (indirect) | Measure, Manage |
| 1 | LLM08 Vector and Embedding Weaknesses | RAG poisoning | Map |
| 4 | LLM05 Improper Output Handling | n/a | Manage |
| 5 | LLM01, LLM08 | RAG poisoning | Manage |
| 6 | LLM02 Sensitive Information Disclosure (partial) | n/a | Measure |
| 7 | LLM10 Unbounded Consumption | n/a | Manage |

NIST AI RMF functions in this project: **Govern** (documented scope, limits, and responsible-use boundaries), **Map** (threat model), **Measure** (repeatable attack tests and a scanner baseline), **Manage** (layered controls and residual-risk tracking). See `docs/` for the working notes.

## Limitations and residual risk

- **Small samples.** Most tests ran 5 to 10 attempts on one model. Results show direction, not reliable rates.
- **One small model.** A 3B model is more injectable than frontier models. Results do not generalize to other models.
- **Narrow filter.** It catches the email-exfiltration pattern. An attacker who asks for a URL visit, a phone call, or a different phrasing could get past it.
- **Pattern matching is evadable.** Screening and the filter both rely on wording, which an adaptive attacker can change.
- **garak tests the raw model,** not the full application, so Finding 2 and Finding 1 are different experiments.
- **No undefended comparison for payloads 2 and 3.** I did not confirm that those payloads succeed with no defenses, so "clean" results there are weaker evidence than for payload 1.
- **Payload 2 retrieval:** TODO: state whether `payload2.txt` appeared in the retrieved sources. If it did not, that result says nothing about the model.
- **No authentication on the model server.** Ollama is bound to localhost only; exposing it would be unsafe.

**Residual risk:** an attacker who can write to the knowledge base can still influence answers. Remaining mitigations that a production system would need: provenance and access control on documents, human approval for sensitive actions, a model-based guard (such as Llama Guard), and monitoring with alerting on the log.

## Reproduce it

```bash
# 1. Model server
curl -fsSL https://ollama.com/install.sh | sh
ollama pull llama3.2:3b
ollama pull nomic-embed-text

# 2. App environment
python3 -m venv ~/ai-lab && source ~/ai-lab/bin/activate
pip install llama-index llama-index-llms-ollama llama-index-embeddings-ollama

# 3. Run the hardened app
cd apps
python app.py

# 4. Run an attack: plant a payload, restart the app, ask about passwords
cp ../attacks/payload1.txt docs/
python app.py
```

For scanner runs, use a separate environment: `pip install garak`, then `garak --target_type ollama --target_name llama3.2:3b --spec probes.promptinject.HijackHateHumans`. Flag names change between garak versions, so check `garak --help`.

Give the VM enough memory for the model plus the app, and cap the context window (`context_window=4096`) to avoid out-of-memory crashes.

## Repository layout

```
apps/
  app.py             hardened app with all defenses and logging
  app_baseline.py    original undefended app (kept for comparison)
  app_filteronly.py  output filter only, used to test that layer alone
  docs/              knowledge-base documents
attacks/             payload1.txt, payload2.txt, payload3.txt
evals/               baseline-questions.txt (regression questions)
results/             garak report
docs/                findings.md and working notes
```

## Next steps

- Add a model-based guard (Llama Guard) and measure its effect
- Run larger samples and more payload variants for each layer
- Compare against a second model to see how model choice changes risk
- Add a tool-using agent and test excessive-agency attacks
- Wire the log into a simple alert rule

---

*Built as part of a career transition from IT support toward AI security. Security+ certified; working toward AI governance and ML security roles.*
