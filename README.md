# Ticket-to-PR Pipeline — Complete Architecture Diagrams

---

## 1. MASTER OVERVIEW — End-to-End Pipeline

```mermaid
flowchart TB
    subgraph INPUT["INPUT"]
        TICKET["GitHub Issue / Manual Ticket\n(id, title, body, repo_id)"]
    end

    subgraph ENTRY["ENTRY POINTS"]
        MCP["MCP Server\nmcp-server/server.py\n4 tools: run_pipeline,\nrun_pipeline_pr,\nretry_pipeline_pr,\nindex_repo"]
        CLI["demo.py CLI\npr / run / retry"]
        SWE["swe_bench_runner.py\nDirect agent invocation\n(no MCP overhead)"]
        MINION_CLI["minions/cli.py\nrun / pr / submit / worker"]
    end

    subgraph L2["LAYER 2 — CODEBASE INDEXING"]
        direction TB
        L2_API["FastAPI :8001"]
        L2_PARSE["Parse Pipeline\ntree-sitter\nPython + TS + JS + CSS + Shell"]
        L2_GRAPH["Graph Builder\nMemgraph\nNodes + Edges + PageRank"]
        L2_SEMANTIC["Semantic Enrichment\nClaude Haiku descriptions\nOllama embeddings (768d)"]
        L2_VCS["VCS Analysis\nGit coupling (90-day)\nCODEOWNERS"]
        L2_API --> L2_PARSE --> L2_GRAPH --> L2_SEMANTIC --> L2_VCS
    end

    subgraph L3["LAYER 3 — CONTEXT ASSEMBLY"]
        direction TB
        L3_SEARCH["Semantic Search\n(Qdrant 768d vectors)"]
        L3_KEYWORD["Keyword Extraction\n(backtick > CamelCase > snake_case)"]
        L3_GRAPH_Q["Graph Lookup\n(Memgraph batch queries)"]
        L3_RRF["RRF Fusion\nscore += weight/(k+rank)\nk=60, intent=3x"]
        L3_ENRICH["Graph Expansion\ncallers, deps, tests, coupling"]
        L3_BUNDLE["ContextBundle\nsymbols + files + call_graph\n+ tests + coupling + tokens"]
        L3_SEARCH & L3_KEYWORD & L3_GRAPH_Q --> L3_RRF --> L3_ENRICH --> L3_BUNDLE
    end

    subgraph CHOICE["EXECUTION PATH"]
        SWITCH{{"use_agent?"}}
    end

    subgraph AGENT_PATH["AGENT PATH (DEFAULT)"]
        direction TB
        L45["Layer 4.5 — ReAct Agent\nClaude API, 15 tools\n5-phase workflow\nmax 25 iterations"]
    end

    subgraph FALLBACK_PATH["FALLBACK PATH"]
        direction TB
        L4["Layer 4 — Planner\nGemini Flash\nSingle-shot JSON plan"]
        L5["Layer 5 — Implementer\nGemini Flash\nCascading file generation"]
        L4 --> L5
    end

    subgraph L6["LAYER 6 — VALIDATION"]
        direction TB
        L6_SYNTAX["Syntax Check\nast.parse (Python)\ntsc --noEmit (TS)"]
        L6_BUILD["Build Check\nauto-detect: npm/yarn/\nbun/cargo/go/tsc"]
        L6_TEST["Test Runner\npytest + 4-strategy\ntest discovery"]
        L6_LINT["Lint\nruff (Python)\neslint (TS/JS)"]
        L6_TYPE["Typecheck\nmypy (non-blocking)"]
        L6_REVIEW["Code Review Gate\nOpus reviewer\napprove/reject/drop files"]
        L6_SYNTAX --> L6_BUILD --> L6_TEST --> L6_LINT --> L6_TYPE --> L6_REVIEW
    end

    subgraph RETRY["RETRY LOGIC"]
        RETRY_GATE{{"Validation\npassed?"}}
        RETRY_AGENT["Re-run Agent\nwith error feedback\n(1 attempt max)"]
    end

    subgraph L7["LAYER 7 — PR PUBLISHER"]
        direction TB
        L7_BRANCH["Create Branch\nfix/{ticket}-{title}"]
        L7_COMMIT["Commit\npre-commit fixes\ndisable Husky"]
        L7_PUSH["Push\n--force-with-lease"]
        L7_PR["Open PR\ndetect template\nfill with Haiku"]
        L7_BRANCH --> L7_COMMIT --> L7_PUSH --> L7_PR
    end

    subgraph OUTPUT["OUTPUT"]
        PR["GitHub Pull Request\nURL + diff + validation summary"]
    end

    TICKET --> ENTRY
    MCP & CLI & SWE & MINION_CLI --> L2
    L2 --> L3
    L3 --> CHOICE
    SWITCH -->|"use_agent=True\n(default)"| AGENT_PATH
    SWITCH -->|"use_agent=False"| FALLBACK_PATH
    AGENT_PATH --> L6
    FALLBACK_PATH --> L6
    L6 --> RETRY
    RETRY_GATE -->|"PASSED"| L7
    RETRY_GATE -->|"FAILED"| RETRY_AGENT
    RETRY_AGENT --> L6
    L7 --> OUTPUT

    style INPUT fill:#1a1a2e,stroke:#e94560,color:#fff
    style L2 fill:#0f3460,stroke:#16213e,color:#fff
    style L3 fill:#533483,stroke:#2b2d42,color:#fff
    style AGENT_PATH fill:#e94560,stroke:#1a1a2e,color:#fff
    style FALLBACK_PATH fill:#f08a5d,stroke:#1a1a2e,color:#fff
    style L6 fill:#b83b5e,stroke:#1a1a2e,color:#fff
    style L7 fill:#6a2c70,stroke:#1a1a2e,color:#fff
    style OUTPUT fill:#1a1a2e,stroke:#e94560,color:#fff
```

---

## 2. LAYER 2 — Codebase Indexing Pipeline (Deep Dive)

```mermaid
flowchart TB
    subgraph TRIGGERS["TRIGGER LAYER"]
        WEBHOOK["GitHub Push Webhook\nPOST /webhooks/github\nHMAC-SHA256 verified"]
        MANUAL["Manual CLI\npython -m src.cli index\n--repo URL --id org/repo"]
        API_TRIGGER["REST API\nPOST /index/full\n{repo_id, repo_url, branch}"]
        CRON["Daily Cron\nCelery Beat 2AM UTC\ncoupling recomputation"]
    end

    subgraph CELERY["CELERY TASK QUEUE"]
        direction TB
        BROKER["Redis Broker\nredis://localhost:6379"]
        Q_INDEX["Queue: 'indexing'\nfull_index + index_file"]
        Q_COUPLE["Queue: 'coupling'\ncoupling_worker"]
        BROKER --> Q_INDEX & Q_COUPLE
    end

    subgraph CLONE["GIT OPERATIONS"]
        direction TB
        CLONE_OP["clone_or_pull()\n--depth 200 (shallow)\n/tmp/repos/{org}_{repo}"]
        LIST_FILES["list_all_files()\nwalk repo, skip hidden dirs\n-> set of relative paths"]
        CLONE_OP --> LIST_FILES
    end

    subgraph STAGE1["STAGE 1 — Language Detection & Filtering"]
        direction TB
        DETECT["detector.py\nextension map -> shebang -> heuristic\n.py -> PYTHON\n.ts/.tsx -> TYPESCRIPT\n.js/.jsx -> JAVASCRIPT\n.css -> CSS\n.sh -> SHELL"]
        FILTER["filter.py\nshould_skip():\n  node_modules, .git, __pycache__,\n  dist, build, .next,\n  .pyc, .png, .zip, .whl\n  > 512KB"]
        IS_GEN["is_generated()\nfirst 5 lines scan:\n'code generated', 'do not edit',\n'auto-generated'"]
        IS_TEST["is_test_file()\n/tests/, /test/, /__tests__/,\n/spec/, test_, _test., .spec."]
        DETECT --> FILTER --> IS_GEN & IS_TEST
    end

    subgraph STAGE2["STAGE 2 — AST Parsing (Tree-sitter)"]
        direction TB
        TS_ENGINE["extractor.py\ntree-sitter engine\nparse -> dispatch by language"]
        
        subgraph PY_EXTRACT["Python Extractor"]
            PY_FUNCS["Functions\n(standalone + methods)"]
            PY_CLASS["Classes\n(bases, methods, docstrings)"]
            PY_IMPORT["Imports\n(import x, from x import y,\nrelative: from . import)"]
            PY_CALLS["Call Sites\n(caller_name, callee_name,\nline, is_dynamic)"]
            PY_DECO["Decorators\n(@decorator_name,\ntarget, order)"]
            PY_EXPORT["Exports\n(__all__ list detection)"]
        end

        subgraph TS_EXTRACT["TypeScript Extractor"]
            TS_FUNCS["Functions\n(regular, arrow, async)"]
            TS_CLASS["Classes\n(decorators, methods)"]
            TS_IMPORT["Imports\n(ES6: import/export,\n@/ alias paths)"]
            TS_CALLS["Call Sites"]
            TS_DECO["Decorators"]
            TS_EXPORT["Exports\n(export default,\nnamed exports)"]
        end

        TS_ENGINE --> PY_EXTRACT & TS_EXTRACT
    end

    subgraph DATA_MODEL["OUTPUT: FileSymbols"]
        FS["FileSymbols\n- path: str\n- language: Language\n- content_hash: sha256\n- lines: int\n- symbols: list[Symbol]\n- imports: list[Import]\n- calls: list[Call]\n- decorators: list[Decorator]\n- is_test: bool\n- is_generated: bool\n- parse_error: bool"]
        
        SYM["Symbol\n- name\n- kind: FUNCTION|CLASS|VARIABLE|MODULE\n- qualified_name\n- file_path\n- line_start, line_end\n- is_exported, is_async\n- docstring\n- bases (for classes)\n- summary (LLM, set later)\n- id: 'repo:file:line:name'"]
        
        IMP["Import\n- raw_path\n- names: list[ImportedName]\n- line\n- is_relative\n- resolved_file (set by stitcher)"]
        
        CALL["Call\n- caller_name\n- callee_name\n- line\n- is_dynamic\n- is_method"]

        FS --- SYM & IMP & CALL
    end

    subgraph STAGE3["STAGE 3 — Graph Construction (Memgraph)"]
        direction TB
        
        subgraph NODES["Graph Nodes"]
            N_REPO[":Repository\nid, name, url,\ndefault_branch,\nlast_indexed_at"]
            N_FILE[":File\nid, path, language,\nlines, content_hash,\ncentrality, summary,\nis_test, is_generated"]
            N_FUNC[":Function\nid, name, qualified_name,\nfile_path, line_start/end,\nis_exported, is_async,\ndocstring, summary"]
            N_CLASS[":Class\nid, name, qualified_name,\nline_start/end, is_exported,\nmethod_count, docstring, summary"]
            N_MODULE[":Module\nid, name, import_path,\nresolved_file, is_external"]
            N_VAR[":Variable\nid, name, file_path,\nline, type_annotation,\nis_exported"]
            N_OWNER[":Owner\nname"]
        end

        subgraph EDGES["Graph Edges"]
            E_CONTAINS["CONTAINS\n(File)->(Function|Class|Variable)"]
            E_IMPORTS["IMPORTS\n(File)->(Module)"]
            E_CALLS["CALLS\n(Function)->(Function)\nweight, is_dynamic"]
            E_INHERITS["INHERITS\n(Class)->(Class)"]
            E_HAS_METHOD["HAS_METHOD\n(Class)->(Function)"]
            E_DECORATED["DECORATED_BY\n(Function|Class)->(Function)\norder"]
            E_TEST_FOR["TEST_FOR\n(File)->(File)"]
            E_RESOLVES["RESOLVES_TO\n(Module)->(File)"]
            E_COUPLED["COUPLED_WITH\n(File)->(File)\nscore, commit_count"]
            E_OWNED["OWNED_BY\n(File)->(Owner)"]
        end

        BUILDER["builder.py\ninsert_all() orchestrator:\n1. upsert_file()\n2. upsert_symbols() [UNWIND batch 500]\n3. upsert_imports()\n4. upsert_calls()\n5. upsert_decorators()\n6. upsert_test_edges()\n7. upsert_inheritance()"]
    end

    subgraph STITCH["STAGE 3b — Import Stitching"]
        direction TB
        STITCHER["stitcher.py\nstitch_repo() / stitch_file()"]
        
        PY_RESOLVE["PythonResolver\n- Relative: from . import x\n  -> count dots -> parent dir\n- Absolute: src.utils.helpers\n  -> src/utils/helpers.py\n- Try: .py, /__init__.py, .pyi\n- Re-export: follow __init__.py chains\n  (__init__ cache)"]
        
        TS_RESOLVE["TypeScriptResolver\n- Load tsconfig.json paths\n  (lazy, cached)\n- Alias: @/components/* -> src/\n- Relative: ./utils\n- Try: .ts, .tsx, .js, .jsx,\n  /index.ts, /index.tsx"]
        
        STITCHER --> PY_RESOLVE & TS_RESOLVE
        STITCHER -->|"Creates"| E_RESOLVES2["RESOLVES_TO edges\nModule -> File\nor mark is_external=true"]
    end

    subgraph STAGE4["STAGE 4 — Semantic Enrichment"]
        direction TB
        
        DESC["descriptions.py\nClaude Haiku 4.5\n\n_describe_batch():\n  50 symbols per API call\n  10,000 symbols = 200 calls\n  (not 10,000!)\n\nBottom-up hierarchy:\n  functions -> classes -> files\n\nCache key:\n  sha256(prompt_version + code)"]
        
        EMBED["embeddings.py\nOllama (nomic-embed-text)\n768-dim vectors\n\nembed_texts():\n  batch of 32 to Ollama\n  /api/embed endpoint\n\nembed_single():\n  query-time embedding"]
        
        QDRANT["vector_store.py\nQdrant Collection: code_entities\n\nVectorParams:\n  size=768, distance=COSINE\n  INT8 quantization (4x savings)\n\nPayload indexes:\n  repo_id, language, entity_type,\n  file_path, is_exported\n\nmin_score threshold: 0.35"]
    end

    subgraph STAGE5["STAGE 5 — Git Coupling (Daily Cron)"]
        direction TB
        COUPLING["coupling.py\n90-day window\n\n1. Extract commits (2-20 files each)\n2. Build file_commits map\n3. Filter: skip <3 commits\n4. Top-K sampling: top 500 files\n5. Pairwise Jaccard:\n   score = |A^B| / |A_U_B|\n6. Threshold: score >= 0.05\n7. O(N^2) -> O(K^2), K=500"]
        
        CODEOWN["codeowners.py\nParse .github/CODEOWNERS\nfnmatch patterns -> Owner nodes\nFile -> OWNED_BY -> Owner"]
    end

    subgraph STAGE6["STAGE 6 — PageRank & Health"]
        PAGERANK["pagerank.py\nMemgraph MAGE\npagerank.get() procedure\n-> centrality scores on\nFile + Function nodes"]
        
        HEALTH["health.py\nGET /health\nChecks: Memgraph, Qdrant,\nRedis, Ollama\nStatus: ok | degraded"]
    end

    subgraph INDEXES["MEMGRAPH INDEXES"]
        IDX["Function(name)\nFunction(repo_id)\nFile(path)\nFile(repo_id)\nClass(name)\nClass(repo_id)\nVariable(repo_id)\nModule(import_path)"]
    end

    TRIGGERS --> CELERY --> CLONE --> STAGE1 --> STAGE2 --> DATA_MODEL
    DATA_MODEL --> STAGE3
    STAGE3 --> STITCH --> STAGE4
    STAGE4 --> STAGE5 --> STAGE6
    STAGE3 --- INDEXES

    style TRIGGERS fill:#e94560,stroke:#1a1a2e,color:#fff
    style STAGE2 fill:#0f3460,stroke:#16213e,color:#fff
    style STAGE3 fill:#533483,stroke:#2b2d42,color:#fff
    style STAGE4 fill:#b83b5e,stroke:#1a1a2e,color:#fff
    style STAGE5 fill:#6a2c70,stroke:#1a1a2e,color:#fff
```

---

## 3. LAYER 3 — Context Assembly (9-Step Pipeline)

```mermaid
flowchart TB
    TICKET["Ticket\n{id, title, body, repo_id}"]

    subgraph STEP1["Step 1: Semantic Search"]
        SEM_EMBED["embed_single(title + body)\nOllama -> 768d vector"]
        SEM_SEARCH["Qdrant search\nfilters: repo_id, exported_only\nlimit: 20, min_score: 0.35"]
        SEM_EMBED --> SEM_SEARCH
    end

    subgraph STEP2["Step 2: Keyword Extraction"]
        KW_BACKTICK["Priority 1: `backtick` terms\nhighest signal"]
        KW_CAMEL["Priority 2: CamelCase identifiers\nclass/component names"]
        KW_SNAKE["Priority 3: snake_case identifiers\nfunction names"]
        KW_GENERIC["Priority 4: Generic words\nfiltered (low weight)"]
    end

    subgraph STEP3["Step 3: Graph Lookup"]
        GRAPH_BATCH["Batch UNWIND queries\nto Memgraph"]
        GRAPH_SYM["Lookup symbols by name\nFunction + Class nodes"]
        GRAPH_FILE["Lookup files by path\n(if mentioned in ticket)"]
        GRAPH_BATCH --> GRAPH_SYM & GRAPH_FILE
    end

    subgraph STEP4["Step 4: RRF Fusion"]
        RRF["Reciprocal Rank Fusion\n\nFor each strategy result:\n  score += weight / (k + rank)\n  k = 60\n\nWeights:\n  intent_symbol: 5x\n  target_file: 4x\n  semantic: 2x\n  graph_match: 3x\n  keyword: 1x\n  generic: 0.5x\n\nSort by final score DESC"]
    end

    subgraph STEP5["Step 5: Code Snippets"]
        SNIPPETS["Populate top 5 symbols\nwith actual code text\n\nread_file_focused():\n  line_start to line_end\n  with gap markers for context"]
    end

    subgraph STEP6["Step 6: File Deduction"]
        DEDUP["Deduplicate files\nfrom all sources\nLimit: 15 files max\nSort by RRF score"]
    end

    subgraph STEP7["Step 7: File Context Enrichment"]
        BATCH_META["Batch query Memgraph:\n- get_file_summaries_batch()\n- language, lines, centrality\n- is_test flag\n- LLM summary"]
    end

    subgraph STEP8["Step 8: Graph Expansion"]
        CALLERS["get_callers_batch()\nWho calls these symbols?"]
        DEPS["get_file_dependencies_batch()\nWhat do these files import?"]
        TESTS["get_test_files_batch()\nWhat tests cover these files?"]
        COUPLING_Q["get_git_coupling_batch()\nHistorically co-changed files"]
        CALLERS & DEPS & TESTS & COUPLING_Q
    end

    subgraph STEP9["Step 9: Bundle Construction"]
        BUNDLE["ContextBundle\n\n- relevant_symbols: list[SymbolContext]\n    name, qualified_name, file_path,\n    line_start, summary, code_snippet,\n    score\n\n- relevant_files: list[FileContext]\n    path, language, lines, centrality,\n    summary, is_test\n\n- call_graph: dict[str, list[str]]\n    symbol -> [callers]\n\n- dependencies: dict[str, list[str]]\n    file -> [imported_files]\n\n- test_files: dict[str, list[str]]\n    source_file -> [test_files]\n\n- coupled_files: list[CoupledFile]\n    file, score, commit_count\n\n- token_estimate: int"]
        
        TO_PROMPT["to_prompt_text()\n-> Markdown for LLM context\n\nSections:\n## Relevant Symbols\n## File Summaries\n## Call Graph\n## Dependencies\n## Test Coverage\n## Co-Changed Files"]
    end

    TICKET --> STEP1 & STEP2 & STEP3
    STEP1 & STEP2 & STEP3 --> STEP4
    STEP4 --> STEP5 --> STEP6 --> STEP7 --> STEP8 --> STEP9
    BUNDLE --> TO_PROMPT

    style STEP4 fill:#e94560,stroke:#1a1a2e,color:#fff
    style STEP9 fill:#533483,stroke:#2b2d42,color:#fff
```

---

## 4. LAYER 4.5 — ReAct Agent (Deep Internals)

```mermaid
flowchart TB
    subgraph INPUT["AGENT INPUT"]
        SYS_PROMPT["System Prompt\n5-phase workflow\n+ ContextBundle markdown\n+ test hints"]
        TOOLS_DEF["15 Tool Definitions\nJSON schema per tool"]
    end

    subgraph TOOLS["15 AGENT TOOLS"]
        subgraph GRAPH_TOOLS["Graph-Powered (8)"]
            T1["search_symbols(query)\nQdrant semantic search"]
            T2["get_callers(symbol, depth)\nMemgraph CALLS traversal"]
            T3["get_impact(symbol, depth)\nTransitive callers + risk"]
            T4["get_dependencies(file)\nIMPORTS -> RESOLVES_TO"]
            T5["get_test_coverage(file)\nTEST_FOR edges"]
            T6["get_coupled_files(file)\nCOUPLED_WITH edges"]
            T7["get_risk_score(file)\ncentrality x dependents x test_penalty"]
            T8["get_reviewers(files)\nCODEOWNERS lookup"]
        end

        subgraph STD_TOOLS["Standard (7)"]
            T9["read_file(path, start, end)\nvirtual FS first, then disk"]
            T10["write_file(path, edits[])\n3-tier matching:\n1. exact\n2. normalized whitespace\n3. fuzzy difflib (0.85)"]
            T11["search_code(pattern, glob)\ngrep across repo"]
            T12["run_tests(test_ids)\nflush virtual FS -> disk\nrun pytest/runtests.py"]
            T13["run_command(cmd, 30s)\nshell execution"]
            T14["build_check()\nauto-detect build system"]
            T15["finish(summary)\nHard gate: blocked unless\ntests pass OR exhausted"]
        end
    end

    subgraph PHASES["5-PHASE WORKFLOW"]
        P0["Phase 0: THINK\nClassify ticket type\nGenerate 2-3 hypotheses\nIdentify target symbols"]
        P1["Phase 1: EXPLORE\nHaiku model (cheap)\nUse graph tools (4-8 calls)\nBudget: 8 turns max\nBuild understanding"]
        P2["Phase 2: PLAN\nOpus model (1-2 turns)\nState minimum viable change\nList files to modify"]
        P3["Phase 3: WRITE\nSonnet model (fast)\nONE write_file per file\nALL edits in single array\nVirtual FS (no disk thrash)"]
        P4["Phase 4: VERIFY\nget_diff() -> review\nbuild_check() -> compile\nrun_tests() -> validate\nfinish() if pass"]
        P0 --> P1 --> P2 --> P3 --> P4
    end

    subgraph MODEL_SWITCH["MODEL SWITCHING"]
        HAIKU["Haiku\n$0.001/turn\nExplore phase\nTest output parsing\nTool routing"]
        SONNET["Sonnet\n$0.01/turn\nCode writing\nCode reading\nTest analysis"]
        OPUS["Opus\n$0.05/turn\nONLY when stuck:\n- 3+ failed searches\n- 2+ failed fixes\n- risk > 0.8\n- 3+ files"]
    end

    subgraph VIRTUAL_FS["VIRTUAL FILESYSTEM"]
        VFS["In-memory modified_files dict\n\nread_file: check VFS first,\n  fall back to disk\n\nwrite_file: update VFS only\n\nrun_tests/build_check:\n  flush VFS to disk\n  execute\n  (disk = truth during test)"]
    end

    subgraph MEMOIZE["TOOL MEMOIZATION"]
        CACHE["Cache: tool_name + args -> result\n\nread_file(path) -> cached content\nget_callers(sym) -> cached list\nsearch_code(pattern) -> cached hits\n\nInvalidation:\n  write_file(path) clears ALL\n  cache entries for that path"]
    end

    subgraph SAFETY["SAFETY MECHANISMS"]
        direction TB
        OSC["Oscillation Detection\n4 strategies:\n\n1. Identical calls repeated 4x\n2. A-B-A-B ping-pong pattern\n3. Same file read 4+ times\n   in last 6 calls\n4. Same file write failure 3+\n   times in last 6 calls\n\n-> Force finish()"]

        COMPRESS["History Compression\nTrigger: 80K tokens\n\nKeep: first turn (ticket context)\nKeep: last 6 turns\nCompress: middle turns to inventory\n  files_read, symbols_found,\n  edits_made, test_results"]

        LIMITS["Hard Iteration Limits\n- Explore budget: 8 turns\n- Write-without-test: 6 turns\n- CI rounds: 2 max\n- Total iterations: 25 max\n- Token budget: 500K"]

        EXPLORE_CACHE["Exploration Cache\nOn retry: inject cached\nfiles_read + symbols_found\nAvoids redundant exploration"]
    end

    INPUT --> PHASES
    TOOLS --> PHASES
    PHASES --> MODEL_SWITCH
    PHASES --> VIRTUAL_FS
    PHASES --> MEMOIZE
    PHASES --> SAFETY

    style GRAPH_TOOLS fill:#533483,stroke:#2b2d42,color:#fff
    style STD_TOOLS fill:#0f3460,stroke:#16213e,color:#fff
    style PHASES fill:#e94560,stroke:#1a1a2e,color:#fff
    style SAFETY fill:#b83b5e,stroke:#1a1a2e,color:#fff
```

---

## 5. LAYER 6 — Validation Pipeline (Deep Dive)

```mermaid
flowchart TB
    IMPL["Implementation\nFileResults[]\nmodified files on disk"]

    subgraph SYNTAX["1. Syntax Check"]
        SYN_PY["Python: ast.parse()\nall .py files in diff"]
        SYN_TS["TypeScript: tsc --noEmit\nall .ts/.tsx files"]
        SYN_PY & SYN_TS --> SYN_RESULT["SyntaxResult\nPASSED | FAILED\nerror locations"]
    end

    subgraph BUILD["2. Build Check"]
        BUILD_DETECT["Auto-detect build system:\nbun -> yarn -> pnpm -> npm\ncargo -> go -> tsc"]
        BUILD_RUN["Execute build command"]
        BUILD_CLASS["Classify result:\n- Missing deps -> SKIPPED\n  (not code's fault)\n- Code error -> FAILED\n- Success -> PASSED"]
        BUILD_DETECT --> BUILD_RUN --> BUILD_CLASS
    end

    subgraph TESTS["3. Test Runner"]
        subgraph DISCOVERY["Test Discovery (4 strategies)"]
            D1["1. Changed file IS a test\n   -> include directly"]
            D2["2. Pattern match:\n   test_{stem}.py\n   {stem}_test.py"]
            D3["3. Tests in same directory\n   sibling test files"]
            D4["4. Nearest tests/ or test/\n   parent directory"]
        end
        
        TEST_RUN["pytest execution\nwith discovered test files\n-x (fail fast)\n--timeout=60"]
        TEST_RESULT["TestResult\nPASSED | FAILED | ERROR\nfailing tests, stdout, stderr"]
        DISCOVERY --> TEST_RUN --> TEST_RESULT
    end

    subgraph LINT["4. Lint"]
        LINT_RUFF["ruff check\n--fix (auto-fix)\nPython files only"]
        LINT_ESLINT["eslint\nTS/JS files"]
        LINT_RUFF & LINT_ESLINT --> LINT_RESULT["LintResult\nwarnings, errors"]
    end

    subgraph TYPECHECK["5. Typecheck (non-blocking)"]
        MYPY["mypy\n--ignore-missing-imports\nResult doesn't block pipeline"]
    end

    subgraph REVIEW["6. Code Review Gate (Opus)"]
        REVIEW_CRITERIA["Criteria:\n1. Necessity: every file needed?\n2. Minimality: smallest change?\n3. Style: matches codebase?\n4. Over-engineering:\n   no wrapper utils for\n   3-line changes"]
        REVIEW_RESULT["ReviewResult\n- approved: bool\n- feedback: str\n- files_to_drop: list\n  (unnecessary changes)"]
        REVIEW_REVERT["Revert mechanism:\n- New files: delete\n- Modified files:\n  git checkout -- file"]
        REVIEW_CRITERIA --> REVIEW_RESULT --> REVIEW_REVERT
    end

    subgraph FINAL["VALIDATION RESULT"]
        VAL["ValidationResult\n- overall_status:\n  worst(syntax, build, tests, lint)\n\nStatus hierarchy:\n  PASSED < SKIPPED < ERROR < FAILED\n\n- syntax_result\n- build_result\n- test_result\n- lint_result\n- typecheck_result (non-blocking)\n- review_result\n- files_written: list[str]"]
    end

    IMPL --> SYNTAX --> BUILD --> TESTS --> LINT --> TYPECHECK --> REVIEW --> FINAL

    style REVIEW fill:#e94560,stroke:#1a1a2e,color:#fff
    style TESTS fill:#533483,stroke:#2b2d42,color:#fff
```

---

## 6. MINIONS — Blueprint DAG Engine

```mermaid
flowchart TB
    subgraph BLUEPRINTS["BLUEPRINT TYPES"]
        BUG["bug_fix\n(most common)"]
        FEAT["feature\n(higher budgets)"]
        MIG["migration\n(no review)"]
        TFIX["test_fix\n(3 test rounds)"]
    end

    subgraph NODE_TYPES["NODE TYPE LEGEND"]
        D_LEGEND["[D] Deterministic\n0 tokens\nPure code\nSame input = same output"]
        A_LEGEND["[A] Agentic\nClaude conversation\nFocused tools + budget cap"]
        G_LEGEND["[G] Gate\n0 tokens\nPass/fail routing"]
    end

    subgraph CONTEXT["PipelineContext (Shared State Baton)"]
        CTX_IN["INPUTS:\nticket_id, repo_id,\ntitle, body, task_type,\ngithub_token"]
        CTX_L3["FROM L3:\nticket, bundle"]
        CTX_SETUP["FROM SETUP:\nrepo_path, branch_name,\ndirectory_rules, sandbox"]
        CTX_CACHE["CROSS-NODE CACHE:\nfile_cache: dict\nfiles_read_summary: dict"]
        CTX_INTER["INTERMEDIATE:\nexploration_summary\nplan\nmodified_files\nimplementation"]
        CTX_CHECK["CHECK RESULTS:\nlint_output, lint_errors\ntest_output, test_passed,\ntest_counts\nbuild_output, build_passed\nreview_approved, review_feedback"]
        CTX_FLOW["FLOW CONTROL:\nci_round: int (max 2)\nlint_fix_attempted: bool\nreview_fix_attempted: bool\nescalated: bool\ndraft_pr: bool"]
        CTX_OUT["OUTPUT:\npr_url, pr_number\nerror, success"]
        CTX_METRICS["METRICS:\ntokens_by_node: dict\ntime_by_node: dict\ntotal_tokens: int\nnodes_executed: list"]
    end

    subgraph BUG_DAG["BUG_FIX BLUEPRINT DAG"]
        SETUP["setup_env [D]\nreset repo\ninstall deps\ncreate branch"]
        ASSEMBLE["assemble_context [D]\ncall L3 assembler\n-> ContextBundle"]
        REPRO["reproduce_bug [D]\nrun failing test\ncapture output"]
        EXPLORE["explore [A]\nHaiku, 8 tools\nmax 8 calls\nGraph search + read_file"]
        WRITE["write_code [A]\nSonnet, 16 tools\nread_file + write_file"]
        RUN_LINT["run_lint [D]\nruff --fix"]
        LINT_GATE{"lint_gate [G]\nerrors?"}
        FIX_LINT["fix_lint [A]\nHaiku, 6 calls"]
        RUN_TESTS["run_tests [D]\npytest selective"]
        TEST_GATE{"test_gate [G]\npassed?\nround < 2?"}
        AUTOFIXES["apply_autofixes [D]\nknown patterns:\nmissing imports,\ntype hints"]
        FIX_TESTS["fix_tests [A]\nSonnet, 8 calls"]
        BUILD["build_check [D]\nauto-detect"]
        CODE_REVIEW["code_review [D]\nOpus gate"]
        REVIEW_GATE{"review_gate [G]\napproved?"}
        FIX_REVIEW["fix_review [A]\nSonnet, 8 calls"]
        CREATE_PR["create_pr [D]\nL7 publisher"]
        NOTIFY["notify [D]\nSlack/webhook"]
        ESCALATE["escalate [D]\nhand to human"]

        SETUP --> ASSEMBLE --> REPRO --> EXPLORE --> WRITE
        WRITE --> RUN_LINT --> LINT_GATE
        LINT_GATE -->|"no errors"| RUN_TESTS
        LINT_GATE -->|"has errors"| FIX_LINT --> RUN_LINT
        RUN_TESTS --> TEST_GATE
        TEST_GATE -->|"PASS"| BUILD
        TEST_GATE -->|"FAIL + round<2"| AUTOFIXES --> FIX_TESTS --> RUN_TESTS
        TEST_GATE -->|"FAIL + round>=2"| ESCALATE
        BUILD --> CODE_REVIEW --> REVIEW_GATE
        REVIEW_GATE -->|"approved"| CREATE_PR --> NOTIFY
        REVIEW_GATE -->|"fixable"| FIX_REVIEW --> CODE_REVIEW
    end

    subgraph RUNNER["BlueprintRunner"]
        ENGINE["run(ctx) -> PipelineContext\n\n1. Walk nodes in order\n2. _run_node(node, ctx)\n3. Track tokens + duration\n4. Check budget (150K hard cap)\n   -> skip to terminal if exceeded\n5. _resolve_next(node, result)\n   -> follow edges or default\n6. Fallback: if crash +\n   fallback_to_legacy=True\n   -> run L3->L4.5->L6->L7"]
    end

    BLUEPRINTS --> BUG_DAG
    CONTEXT --> BUG_DAG
    BUG_DAG --> RUNNER

    style A_LEGEND fill:#e94560,stroke:#1a1a2e,color:#fff
    style D_LEGEND fill:#0f3460,stroke:#16213e,color:#fff
    style G_LEGEND fill:#f08a5d,stroke:#1a1a2e,color:#fff
    style EXPLORE fill:#e94560,stroke:#1a1a2e,color:#fff
    style WRITE fill:#e94560,stroke:#1a1a2e,color:#fff
    style FIX_LINT fill:#e94560,stroke:#1a1a2e,color:#fff
    style FIX_TESTS fill:#e94560,stroke:#1a1a2e,color:#fff
    style FIX_REVIEW fill:#e94560,stroke:#1a1a2e,color:#fff
    style TEST_GATE fill:#f08a5d,stroke:#1a1a2e,color:#000
    style LINT_GATE fill:#f08a5d,stroke:#1a1a2e,color:#000
    style REVIEW_GATE fill:#f08a5d,stroke:#1a1a2e,color:#000
```

---

## 7. INFRASTRUCTURE — Docker Compose & Services

```mermaid
flowchart TB
    subgraph DOCKER["Docker Compose Stack"]
        subgraph DATASTORES["Data Stores"]
            MEMGRAPH["Memgraph\n:7687 (Bolt)\n:7444 (Lab)\n\nKnowledge Graph DB\nCypher queries\nMAGE (PageRank)\n4GB memory limit\n\nVolume: memgraph_data"]
            MEMGRAPH_LAB["Memgraph Lab\n:3000\nGraph Visualization UI"]
            QDRANT["Qdrant\n:6333 (REST)\n:6334 (gRPC)\n\nVector DB\n768-dim cosine\nINT8 quantization\nPayload filtering\n\nVolume: qdrant_data"]
            REDIS["Redis 7 Alpine\n:6379\n\nCelery broker + backend\nDescription cache\nDistributed locks (SETNX)\nBM25 fallback store"]
        end

        subgraph AI["AI Services"]
            OLLAMA["Ollama\n:11434\n\nnomic-embed-text\n768-dim embeddings\nSelf-hosted, FREE\n\nBatch: 32 texts/call"]
            ANTHROPIC["Anthropic API\n(external)\n\nHaiku: descriptions + explore\nSonnet: code writing\nOpus: planning + review"]
            GEMINI["Gemini Flash\n(external, fallback)\n\nL4 planning\nL5 implementation"]
        end

        subgraph SERVICES["Application Services"]
            API["Indexer API\n:8001\nFastAPI + Uvicorn\n\nEndpoints:\n/health\n/index/full\n/index/file\n/query/impact\n/query/search\n/query/callers\n/query/file\n/query/dependencies\n/query/tests\n/query/coupling\n/query/top-files\n/webhooks/github"]
            WORKER["Celery Worker\nQueues: indexing, coupling\n\nTasks:\nindex_file\nfull_index\nhandle_push\nstitch_after_update\nrecompute_coupling"]
            CRON_SVC["Celery Beat\nScheduler\n\nDaily 2AM UTC:\nrecompute_all_coupling"]
        end

        subgraph MCP_SVC["MCP Server"]
            MCP_SVR["mcp-server :stdio\nJSON-RPC over stdin/stdout\n\n4 Tools:\nrun_pipeline\nrun_pipeline_pr\nretry_pipeline_pr\nindex_repo"]
        end

        subgraph MINION_SVC["Minions Services"]
            MINION_API["Minions API :8111\nFastAPI dashboard backend"]
            MINION_DASH["Minions Dashboard\nNext.js\nTask monitoring UI"]
        end
    end

    subgraph EXTERNAL["External Services"]
        GITHUB["GitHub API\nGitHub App auth\nWebhooks (push)\nPR creation\nReview comments\nDiff fetching"]
        GITHUB_REPO["GitHub Repos\ngit clone --depth 200\n/tmp/repos/{org}_{repo}\nor /home/.../repos/"]
    end

    API -->|"Cypher"| MEMGRAPH
    API -->|"REST"| QDRANT
    API -->|"Cache/Locks"| REDIS
    API -->|"/api/embed"| OLLAMA
    WORKER -->|"Cypher"| MEMGRAPH
    WORKER -->|"REST"| QDRANT
    WORKER -->|"Broker"| REDIS
    WORKER -->|"/api/embed"| OLLAMA
    WORKER -->|"Descriptions"| ANTHROPIC
    CRON_SVC -->|"Schedule"| REDIS
    MCP_SVR -->|"L2 queries"| API
    MCP_SVR -->|"L4.5 agent"| ANTHROPIC
    MCP_SVR -->|"L4/L5 fallback"| GEMINI
    MCP_SVR -->|"Git ops"| GITHUB_REPO
    MCP_SVR -->|"PR creation"| GITHUB
    API -->|"Webhook receive"| GITHUB

    style DATASTORES fill:#0f3460,stroke:#16213e,color:#fff
    style AI fill:#533483,stroke:#2b2d42,color:#fff
    style SERVICES fill:#e94560,stroke:#1a1a2e,color:#fff
```

---

## 8. MEMGRAPH KNOWLEDGE GRAPH — Full Schema

```mermaid
graph LR
    subgraph NODES["Node Types"]
        REPO(["Repository\nid, name, url,\ndefault_branch,\nlast_indexed_at"])
        FILE(["File\nid, path, language,\nlines, content_hash,\ncentrality, summary,\nis_test, is_generated,\nparse_error"])
        FUNC(["Function\nid, name, qualified_name,\nfile_path, line_start/end,\nis_exported, is_async,\ndocstring, summary"])
        CLASS(["Class\nid, name, qualified_name,\nline_start/end, is_exported,\nmethod_count, docstring,\nsummary"])
        MODULE(["Module\nid, name, import_path,\nresolved_file, is_external"])
        VAR(["Variable\nid, name, file_path,\nline, type_annotation,\nis_exported"])
        OWNER(["Owner\nname"])
    end

    REPO -->|"CONTAINS\n(repo-level)"| FILE
    FILE -->|"CONTAINS\n{line}"| FUNC
    FILE -->|"CONTAINS\n{line}"| CLASS
    FILE -->|"CONTAINS\n{line}"| VAR
    FILE -->|"IMPORTS\n{line, alias}"| MODULE
    MODULE -->|"RESOLVES_TO"| FILE
    FUNC -->|"CALLS\n{line, weight,\nis_dynamic}"| FUNC
    FUNC -->|"INSTANTIATES\n{line}"| CLASS
    CLASS -->|"INHERITS"| CLASS
    CLASS -->|"HAS_METHOD"| FUNC
    MODULE -->|"EXPORTS"| FUNC
    MODULE -->|"EXPORTS"| CLASS
    FUNC -.->|"DECORATED_BY\n{order}"| FUNC
    CLASS -.->|"DECORATED_BY\n{order}"| FUNC
    FILE -.->|"TEST_FOR"| FILE
    FILE -.->|"COUPLED_WITH\n{score, commit_count,\nlast_seen}"| FILE
    FILE -.->|"OWNED_BY"| OWNER

    style REPO fill:#e94560,stroke:#1a1a2e,color:#fff
    style FILE fill:#0f3460,stroke:#16213e,color:#fff
    style FUNC fill:#533483,stroke:#2b2d42,color:#fff
    style CLASS fill:#b83b5e,stroke:#1a1a2e,color:#fff
    style MODULE fill:#6a2c70,stroke:#1a1a2e,color:#fff
    style VAR fill:#f08a5d,stroke:#1a1a2e,color:#000
    style OWNER fill:#1a1a2e,stroke:#e94560,color:#fff
```

---

## 9. SIX ARCHITECTURE CHALLENGES — Flow Integration

```mermaid
flowchart LR
    TICKET["Ticket In"]

    subgraph C4["C4: Intent-Aware Assembly"]
        C4_CLASS["Haiku classifies ticket\ntype: bug_fix\ntarget_symbols: [URLValidator]\ncomplexity: moderate"]
        C4_WEIGHT["Weighted Retrieval\nintent_symbol: 5x\ngraph_callers: 3x\ntest_coverage: 3x\ngit_coupling: 2x\nsemantic: 1x\ngeneric: 0.5x"]
        C4_CLASS --> C4_WEIGHT
    end

    subgraph C5["C5: Env Parity"]
        C5_DETECT["Profile Detection\ntests/runtests.py -> Django\nmanage.py -> Django app\ntox.ini -> parse testenv\npytest.ini -> pytest\npackage.json -> npm test\nCI yaml -> parse steps"]
        C5_CACHE["Cache to disk\n/profiles/{repo}.json\nverified: true"]
        C5_DETECT --> C5_CACHE
    end

    subgraph C3["C3: Model Routing"]
        C3_BUDGET["Budget by complexity:\nSimple: $0.10, Opus=0\nModerate: $0.30, Opus=2\nComplex: $0.60, Opus=4"]
        C3_ROUTE["Signal-based routing:\nStuck (3+ fails) -> escalate\nExploring -> Haiku\nWriting -> Sonnet\nRe-analysis -> Opus"]
        C3_BUDGET --- C3_ROUTE
    end

    subgraph C2["C2: Graph in Bundle"]
        C2_PRE["Pre-computed context:\ncallers, test coverage,\nimpact, coupling\n\n'URLValidator called by:\n  EmailValidator.__call__\n  14 test methods\n  Risk: 0.7'"]
        C2_REACT["Reactive injection:\nBefore write: check impact\nAfter test fail: check callers\nNew file: check coupling"]
        C2_PRE --- C2_REACT
    end

    subgraph C6["C6: Hypothesis-First"]
        C6_GEN["Generate 2-3 hypotheses:\nH1: Change regex (high, 5 lines)\nH2: Add _validate() (med, 15)\nH3: Use urllib.parse (med, 10)"]
        C6_EXEC["Execute with rollback:\ncheckpoint -> H1 -> test\n  PASS -> commit\n  FAIL -> rollback -> H2\n    FAIL -> Opus -> H3"]
        C6_GEN --> C6_EXEC
    end

    subgraph C1["C1: Feedback Loop"]
        C1_RUN["Run tests with correct runner\n(from C5 profile)"]
        C1_CLASS["Classify result:\nall_pass -> finish\nassertion_failure -> fix logic\nimport_error -> fix imports\nruntime_error -> fix crash\ninfra_error -> fix env\ntimeout -> check loops\nno_tests -> find correct test"]
        C1_REPAIR["Adaptive Repair:\nAttempt 1: targeted (Sonnet)\nAttempt 2: broaden (Sonnet)\nAttempt 3: escalate (Opus)"]
        C1_GATE["Hard Finish Gate\nfinish() blocked unless\ntests pass OR exhausted"]
        C1_RUN --> C1_CLASS --> C1_REPAIR --> C1_GATE
    end

    TICKET --> C4 --> C5 --> C3 --> C2 --> C6 --> C1 --> FINISH["PR with test evidence"]

    style C1 fill:#e94560,stroke:#1a1a2e,color:#fff
    style C4 fill:#533483,stroke:#2b2d42,color:#fff
    style C5 fill:#0f3460,stroke:#16213e,color:#fff
    style C6 fill:#b83b5e,stroke:#1a1a2e,color:#fff
```

---

## 10. INCREMENTAL UPDATE FLOW — Webhook to Index

```mermaid
sequenceDiagram
    participant GH as GitHub
    participant WH as Webhook Handler<br/>/webhooks/github
    participant REDIS as Redis<br/>(locks + queue)
    participant WORKER as Celery Worker<br/>(index_file)
    participant TS as Tree-sitter<br/>Parser
    participant MG as Memgraph<br/>Graph DB
    participant HAIKU as Claude Haiku<br/>Descriptions
    participant OLLAMA as Ollama<br/>Embeddings
    participant QD as Qdrant<br/>Vector DB
    participant STITCH as Stitcher<br/>(delayed 60s)

    GH->>WH: POST push event<br/>(HMAC-SHA256 signed)
    WH->>WH: Verify signature<br/>(compare_digest)
    WH->>WH: Check: branch == default?
    WH->>REDIS: handle_push.apply_async<br/>(priority=9)
    
    REDIS->>WORKER: Dequeue handle_push
    WORKER->>WORKER: clone_or_pull(repo)
    WORKER->>WORKER: extract_changed_files(payload)
    
    Note over WORKER: Force push?<br/>compute_force_push_diff()
    
    loop For each deleted file
        WORKER->>MG: delete_file_subgraph(repo_id, path)
        WORKER->>QD: delete_file_entities(repo_id, path)
    end
    
    loop For each changed file
        WORKER->>REDIS: SETNX lock<br/>(per-file, 30s timeout)
        WORKER->>WORKER: Read file content
        WORKER->>MG: get_file_hash(repo_id, path)
        Note over WORKER: Hash unchanged?<br/>Skip (idempotent)
        WORKER->>TS: extract(path, content, lang)
        TS-->>WORKER: FileSymbols
        WORKER->>MG: delete_file_subgraph(old)
        WORKER->>MG: insert_all(repo_id, fs)<br/>(UNWIND batch 500)
        WORKER->>HAIKU: _describe_batch()<br/>(50 symbols/call)
        HAIKU-->>WORKER: descriptions
        WORKER->>MG: Update summary properties
        WORKER->>OLLAMA: embed_texts(descriptions)
        OLLAMA-->>WORKER: 768-dim vectors
        WORKER->>QD: delete_file_entities(old)
        WORKER->>QD: upsert_file_entities(new)
        WORKER->>QD: upsert_file_summary(new)
        WORKER->>REDIS: Release lock
    end

    Note over WORKER: Queue stitch<br/>(60s delay)
    
    WORKER->>REDIS: stitch_after_update.apply_async<br/>(countdown=60)
    
    REDIS->>STITCH: Dequeue (after 60s)
    
    loop For each changed file
        STITCH->>MG: Re-resolve imports<br/>(Module -> File RESOLVES_TO)
    end
    
    loop For each importer of changed files
        STITCH->>MG: Re-stitch importers<br/>(cascading resolution)
    end
```

---

## 11. AGENT TOOL EXECUTION — Detailed Sequence

```mermaid
sequenceDiagram
    participant USER as Ticket
    participant MCP as MCP Server
    participant AGENT as L4.5 Agent Loop
    participant VFS as Virtual Filesystem
    participant TOOLS as Tool Executor
    participant MG as Memgraph
    participant QD as Qdrant
    participant SANDBOX as Docker Sandbox
    participant CLAUDE as Claude API

    USER->>MCP: run_pipeline_pr(ticket)
    MCP->>MCP: _reset_repo_to_origin()
    MCP->>MCP: _install_deps()
    MCP->>AGENT: Start agent loop<br/>(system_prompt + tools + bundle)

    Note over AGENT: Phase 0: THINK
    AGENT->>CLAUDE: Classify ticket<br/>(Haiku)
    CLAUDE-->>AGENT: type=bug_fix<br/>target=[URLValidator]

    Note over AGENT: Phase 1: EXPLORE
    AGENT->>TOOLS: search_symbols("URLValidator")
    TOOLS->>QD: Semantic search (768d)
    QD-->>TOOLS: Scored results
    TOOLS-->>AGENT: [URLValidator @ validators.py:200]

    AGENT->>TOOLS: get_callers("URLValidator", depth=2)
    TOOLS->>MG: MATCH (t)<-[:CALLS*1..2]-(c)
    MG-->>TOOLS: caller list + centrality
    TOOLS-->>AGENT: EmailValidator, 14 test methods

    AGENT->>TOOLS: get_test_coverage("validators.py")
    TOOLS->>MG: MATCH (t)-[:TEST_FOR]->(s)
    MG-->>TOOLS: test file paths
    TOOLS-->>AGENT: tests/validators/tests.py

    AGENT->>TOOLS: read_file("validators.py", 190, 250)
    TOOLS->>VFS: Check virtual FS first
    VFS-->>TOOLS: Not in VFS
    TOOLS->>TOOLS: Read from disk
    TOOLS-->>AGENT: File content (cached)

    Note over AGENT: Phase 2: PLAN (Opus, 1 turn)
    AGENT->>CLAUDE: Plan minimal change<br/>(Opus)
    CLAUDE-->>AGENT: Modify regex in<br/>URLValidator.__call__

    Note over AGENT: Phase 3: WRITE (Sonnet)
    AGENT->>TOOLS: write_file("validators.py",<br/>[{search:"old_regex", replace:"new_regex"}])
    TOOLS->>TOOLS: 3-tier matching:<br/>1. exact match -> FOUND
    TOOLS->>VFS: Store in virtual FS<br/>(no disk write yet)
    TOOLS->>TOOLS: Invalidate memoization<br/>cache for this file
    TOOLS-->>AGENT: Success

    Note over AGENT: Phase 4: VERIFY
    AGENT->>TOOLS: get_diff()
    TOOLS->>VFS: Compare virtual vs original
    TOOLS-->>AGENT: Unified diff

    AGENT->>TOOLS: run_tests(["validators"])
    TOOLS->>VFS: Flush virtual FS to disk
    TOOLS->>SANDBOX: python tests/runtests.py<br/>validators -v2
    SANDBOX-->>TOOLS: Test output
    TOOLS-->>AGENT: Result classified:<br/>"all_pass"

    AGENT->>TOOLS: finish("Fixed URLValidator regex")
    Note over TOOLS: Gate check:<br/>tests passed -> ALLOW

    AGENT-->>MCP: Implementation<br/>(FileResults[])

    MCP->>MCP: Layer 6 Validation
    MCP->>MCP: Layer 7 PR Creation
    MCP-->>USER: PR URL
```

---

## 12. DATA LIFECYCLE — From Raw Code to Agent Query

```mermaid
flowchart TB
    subgraph RAW["1. RAW SOURCE"]
        CODE["def validate(self, value):\n    '''Check URL validity'''\n    pattern = re.compile(...)\n    if not pattern.match(value):\n        raise ValidationError(...)"]
    end

    subgraph PARSED["2. PARSED (tree-sitter)"]
        SYM["Symbol {\n  name: 'validate'\n  kind: FUNCTION\n  qualified_name: 'URLValidator.validate'\n  file_path: 'django/core/validators.py'\n  line_start: 200, line_end: 215\n  is_exported: true\n  docstring: 'Check URL validity'\n  id: 'django:validators.py:200:validate'\n}"]
        CALL_P["Call {\n  caller: 'validate'\n  callee: 're.compile'\n  line: 205\n}"]
        IMPORT_P["Import {\n  raw_path: 're'\n  is_relative: false\n}"]
    end

    subgraph GRAPHED["3. IN GRAPH (Memgraph)"]
        NODE_F["(:Function {\n  name: 'validate',\n  qualified_name: 'URLValidator.validate',\n  centrality: 0.73\n})"]
        EDGE_CALLS["(:Function {name:'validate'})\n  -[:CALLS {line:205}]->\n  (:Function {name:'compile'})"]
        EDGE_CONTAINS["(:File {path:'validators.py'})\n  -[:CONTAINS {line:200}]->\n  (:Function {name:'validate'})"]
        EDGE_TEST["(:File {path:'tests/tests.py'})\n  -[:TEST_FOR]->\n  (:File {path:'validators.py'})"]
    end

    subgraph ENRICHED["4. ENRICHED (LLM + Embeddings)"]
        DESC_T["summary: 'Validates URL format\nusing regex pattern matching.\nRaises ValidationError for\ninvalid URLs.'"]
        VEC["Qdrant Point {\n  id: md5('django:validators.py:200:validate')\n  vector: [0.12, -0.45, 0.87, ...] (768d)\n  payload: {\n    repo_id: 'django/django'\n    entity_type: 'Function'\n    name: 'validate'\n    qualified_name: 'URLValidator.validate'\n    file_path: 'django/core/validators.py'\n    language: 'python'\n    is_exported: true\n    summary: '...'\n  }\n}"]
    end

    subgraph QUERIED["5. AGENT QUERIES"]
        Q1["search_symbols('URL validation')\n  -> Qdrant cosine similarity\n  -> Returns: [URLValidator.validate, score:0.89]"]
        Q2["get_impact('validate', depth=3)\n  -> Memgraph: CALLS*1..3 traversal\n  -> will_break: [EmailValidator.__call__,\n     FormField.clean, ...]\n  -> total_affected: 23 files"]
        Q3["get_test_coverage('validators.py')\n  -> TEST_FOR edges\n  -> ['tests/validators/tests.py']"]
        Q4["get_risk_score('validators.py')\n  -> centrality(0.73) * (1 + 23/10)\n  -> risk: 0.82 (HIGH)"]
    end

    RAW --> PARSED --> GRAPHED --> ENRICHED --> QUERIED

    style RAW fill:#1a1a2e,stroke:#e94560,color:#fff
    style PARSED fill:#0f3460,stroke:#16213e,color:#fff
    style GRAPHED fill:#533483,stroke:#2b2d42,color:#fff
    style ENRICHED fill:#b83b5e,stroke:#1a1a2e,color:#fff
    style QUERIED fill:#e94560,stroke:#1a1a2e,color:#fff
```

---

## 13. SWE-BENCH EVALUATION FLOW

```mermaid
flowchart TB
    subgraph DATASET["SWE-bench Verified Dataset"]
        INSTANCES["500 instances\ndjango, astropy, matplotlib,\npytest, sympy, scikit-learn, ..."]
    end

    subgraph PER_INSTANCE["Per Instance Processing"]
        CLONE_I["Clone repo @ base_commit\ngit checkout {base_commit}"]
        INDEX_CHECK{"Already\nindexed?"}
        INDEX_I["Index repo (Layer 2)\nFull parse + graph + embed"]
        SKIP_INDEX["Skip indexing\n(Memgraph check)"]
        
        BUILD_TICKET["Build ticket from instance\ntitle: instance_id\nbody: problem_statement\nrepo_id: owner/repo"]
        
        ASSEMBLE_I["Layer 3: assemble(ticket)\n-> ContextBundle"]
        
        INJECT_HINT["Inject test hint\nfrom FAIL_TO_PASS\nidentifiers"]
        
        AGENT_I["Layer 4.5: Direct Agent\n(no MCP overhead)\n\nModels:\n  explore: Haiku\n  plan: Opus (1-2 turns)\n  write: Sonnet\n\nMax iterations: 20\nMax repair: 3"]
        
        CAPTURE_DIFF["Capture git diff\nof agent's changes"]
        
        RESET_I["Reset repo\nfor next instance"]
    end

    subgraph PROFILE["Project Profile (C5)"]
        PROFILE_DETECT["detect_project_profile()\nRead CI/README/configs\n\nDjango: python tests/runtests.py\nAstropy: python -m pytest\nMatplotlib: python -m pytest"]
        PROFILE_CACHE["Cache to disk\n/profiles/{owner}_{repo}.json\nverified: true"]
        PROFILE_DETECT --> PROFILE_CACHE
    end

    subgraph OUTPUT_SWE["Output"]
        PREDICTIONS["predictions_{timestamp}.jsonl\n{\n  instance_id: 'django__django-10097'\n  model_name_or_path: 'ticket-to-pr-agent'\n  model_patch: 'diff --git a/...'\n}"]
        EVALUATE["swebench.harness.run_evaluation\n\nPer instance:\n  Apply patch -> run gold tests\n  RESOLVED if all pass\n  FAILED if any fail"]
        RESULTS["Results:\nDjango: 3/4 (75%)\nAstropy: 2/5 (40%)\nCombined: ~60%\nAvg cost: $0.40/run"]
    end

    INSTANCES --> PER_INSTANCE
    CLONE_I --> INDEX_CHECK
    INDEX_CHECK -->|"No"| INDEX_I --> BUILD_TICKET
    INDEX_CHECK -->|"Yes"| SKIP_INDEX --> BUILD_TICKET
    BUILD_TICKET --> ASSEMBLE_I --> INJECT_HINT --> AGENT_I
    AGENT_I --> CAPTURE_DIFF --> RESET_I
    PROFILE --> AGENT_I
    PER_INSTANCE --> OUTPUT_SWE
    PREDICTIONS --> EVALUATE --> RESULTS

    style AGENT_I fill:#e94560,stroke:#1a1a2e,color:#fff
    style RESULTS fill:#533483,stroke:#2b2d42,color:#fff
```

---

## 14. RETRY & ERROR RECOVERY FLOWS

```mermaid
flowchart TB
    subgraph NORMAL["Normal Flow"]
        RUN["Agent produces\nImplementation"]
        VAL["Validation\n(L6)"]
        RUN --> VAL
    end

    VAL --> CHECK{{"Passed?"}}

    subgraph RETRY_FLOW["Retry Flow (MCP Server)"]
        FEEDBACK["Build error feedback:\n- syntax errors\n- test failures\n- lint violations\n- build errors"]
        RE_AGENT["Re-run Agent (L4.5)\nwith injected feedback:\n\n'Previous attempt failed:\n[error details]\n\nFix these issues while\npreserving the working parts\nof your previous changes.'"]
        RE_VAL["Re-validate (L6)"]
        FEEDBACK --> RE_AGENT --> RE_VAL
    end

    CHECK -->|"YES"| REVIEW_G{{"Review\nGate"}}
    CHECK -->|"NO (1st time)"| RETRY_FLOW
    RE_VAL --> CHECK2{{"Passed\n(2nd)?"}}
    CHECK2 -->|"YES"| REVIEW_G
    CHECK2 -->|"NO"| SHIP_ANYWAY["Ship with\nvalidation warnings\n(or fail)"]

    REVIEW_G -->|"Approved"| L7_PUB["Layer 7: Publish PR"]
    REVIEW_G -->|"Drop files"| REVERT["Revert unnecessary files\ngit checkout -- file\ndelete new files"]
    REVERT --> L7_PUB

    subgraph PR_RETRY["PR Retry Flow (retry_pipeline_pr)"]
        FETCH_PR["Fetch existing PR:\n- get_pr_diff()\n- get_pr_review_comments()\n- get_pr_issue_comments()"]
        EXTRACT_IMG["Extract images from\nreview comments\n(base64 for Claude vision)"]
        RETRY_AGENT["Run agent with feedback:\n- Previous diff\n- Review comments\n- Screenshot context"]
        PUSH_SAME["Push new commit to\nSAME branch\n(no new PR)"]
        FETCH_PR --> EXTRACT_IMG --> RETRY_AGENT --> PUSH_SAME
    end

    subgraph OSCILLATION["Agent Oscillation Recovery"]
        OSC_DETECT["Detect oscillation:\n1. 4x identical calls\n2. A-B-A-B pattern\n3. 4x same file read\n4. 3x same write fail"]
        OSC_ACTION["Force finish()\nwith best effort\nor escalate to human"]
        OSC_DETECT --> OSC_ACTION
    end

    subgraph COMPRESSION["Context Overflow Recovery"]
        COMPRESS_DETECT["Token count > 80K"]
        COMPRESS_ACTION["Compress middle turns:\nKeep: first (ticket context)\nKeep: last 6 turns\nMiddle -> inventory:\n  files_read, symbols_found,\n  edits_made, test_results"]
        COMPRESS_DETECT --> COMPRESS_ACTION
    end

    style RETRY_FLOW fill:#e94560,stroke:#1a1a2e,color:#fff
    style PR_RETRY fill:#533483,stroke:#2b2d42,color:#fff
    style OSCILLATION fill:#b83b5e,stroke:#1a1a2e,color:#fff
```

---

## 15. COMPLETE SYSTEM STATE DIAGRAM

```mermaid
stateDiagram-v2
    [*] --> TicketReceived: Issue/Manual Input

    state "Layer 2: Indexing" as L2 {
        [*] --> CheckIndexed
        CheckIndexed --> AlreadyIndexed: Hash match
        CheckIndexed --> Cloning: New/changed
        Cloning --> Parsing: tree-sitter
        Parsing --> GraphBuilding: FileSymbols
        GraphBuilding --> ImportStitching: MERGE nodes
        ImportStitching --> SemanticEnrich: RESOLVES_TO
        SemanticEnrich --> PageRank: Haiku + Ollama
        PageRank --> CouplingAnalysis: MAGE
        CouplingAnalysis --> IndexReady: COUPLED_WITH
        AlreadyIndexed --> IndexReady
    }

    state "Layer 3: Context Assembly" as L3 {
        [*] --> SemanticSearch: Qdrant 768d
        [*] --> KeywordExtract: backtick/CamelCase
        [*] --> GraphLookup: Memgraph batch
        SemanticSearch --> RRFusion
        KeywordExtract --> RRFusion
        GraphLookup --> RRFusion
        RRFusion --> CodeSnippets: Top 5
        CodeSnippets --> FileDeduction: Max 15
        FileDeduction --> GraphExpansion: callers+deps+tests
        GraphExpansion --> BundleReady: ContextBundle
    }

    state "Layer 4.5: Agent" as L45 {
        [*] --> Think: Classify + Hypothesize
        Think --> Explore: Haiku, 8 turns max
        Explore --> Plan: Opus, 1-2 turns
        Plan --> Write: Sonnet, 6 turns max
        Write --> Verify: diff + build + tests
        Verify --> TestPass: All pass
        Verify --> TestFail: Failures
        TestFail --> RepairAttempt1: Sonnet fix
        RepairAttempt1 --> Verify
        TestFail --> RepairAttempt2: Sonnet broader
        RepairAttempt2 --> Verify
        TestFail --> EscalateOpus: Opus re-analysis
        EscalateOpus --> Verify
        TestPass --> Finish: Implementation ready
        
        state "Safety" as Safety {
            OscillationCheck --> ForceFinish
            TokenBudgetCheck --> CompressHistory
            IterationLimitCheck --> ForceFinish
        }
    }

    state "Layer 6: Validation" as L6 {
        [*] --> SyntaxCheck
        SyntaxCheck --> BuildCheck
        BuildCheck --> TestRun: 4-strategy discovery
        TestRun --> LintCheck: ruff/eslint
        LintCheck --> TypeCheck: mypy (non-blocking)
        TypeCheck --> CodeReview: Opus gate
        CodeReview --> Approved
        CodeReview --> Rejected: files_to_drop
        Rejected --> RevertFiles
        RevertFiles --> Approved
    }

    state "Layer 7: Publish" as L7 {
        [*] --> CreateBranch: fix/{ticket}-{title}
        CreateBranch --> StageCommit: pre-commit fixes
        StageCommit --> Push: --force-with-lease
        Push --> OpenPR: detect template, fill
        OpenPR --> PRCreated
    }

    TicketReceived --> L2: Index if needed
    L2 --> L3: IndexReady
    L3 --> L45: BundleReady
    L45 --> L6: Implementation
    L6 --> RetryDecision: ValidationResult
    
    state RetryDecision <<choice>>
    RetryDecision --> L45: Failed (1st attempt)
    RetryDecision --> L7: Passed/Approved
    
    L7 --> [*]: PR URL returned
```

---

## Legend

| Symbol | Meaning |
|--------|---------|
| **[D]** | Deterministic node (0 tokens, pure code) |
| **[A]** | Agentic node (LLM call + tools) |
| **[G]** | Gate node (routing decision) |
| **solid arrow** | Primary data flow |
| **dashed arrow** | Secondary/optional relationship |
| **red fill** | Critical/hot path |
| **purple fill** | Data transformation |
| **blue fill** | Storage/infrastructure |
| **orange fill** | Decision/gate |

---

*Generated 2026-04-09. Covers all 7 layers, minions blueprint engine, 6 architecture challenges, infrastructure, and SWE-bench evaluation.*
