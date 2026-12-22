# Plan: Help center knowledge base

- Spec: specs/04-knowledge-base/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build the whole feature in one pure-Python module, `copilot/knowledge.py`, with no chat model and no global data. `load_help_pages` reads the Markdown help pages into LangChain `Document`s, `split_pages` splits them at `##` headings and long sections, `build_index` rebuilds a Qdrant collection through `langchain-qdrant`'s `QdrantVectorStore`, and `HelpSearch` embeds queries with the same embeddings object and returns the top 3 chunks above `min_score`. Settings stay in `copilot/config.py`: `get_vector_client()` and `get_embeddings()` already exist from setup; add small helpers for collection name and cutoff so `knowledge.py` and `cli.py` never read `.env` or create models themselves. Add the terminal `rebuild-index` command in `copilot/cli.py`. Tests use `fake_embeddings()`, `memory_qdrant()` or a temporary local Qdrant path, never Gemini, Qdrant Cloud or `.env`.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/knowledge.py` | New | `load_help_pages`, `split_pages`, `build_index`, `HelpSearch` with `search(query)`; metadata/source handling; safe Qdrant error handling. |
| `copilot/config.py` | Changed | Keep existing `get_embeddings()` and `get_vector_client()`; add small setting helpers `qdrant_collection()` and `min_score()` (defaults `quickbasket_help`, `0.6`) so settings are read in one place. No model creation in `knowledge.py`. |
| `copilot/cli.py` | Changed | Add `rebuild-index` command that builds the collection using settings and prints pages and chunks. Existing staff chat/logs commands unchanged. |
| `tests/test_knowledge.py` | New | Offline tests for K1-a to K8-b using real `data/help/` pages, `fake_embeddings()`, `memory_qdrant()`, temporary Qdrant folder and controlled stubs for cutoff/error cases. |
| `tests/fakes.py` | No change | Reuse existing `fake_embeddings()` (`DeterministicFakeEmbedding(size=64)`) and `memory_qdrant()` (`QdrantClient(":memory:")`). |

## 3. Data
Help pages are `Document`s (page text plus metadata). Chunks are `Document`s with metadata `file`, `title`, `heading`, `source`:

```text
Loaded page:
  page_content = "# Refund time limits\n\n## Fresh items\nFruit, vegetables..."
  metadata = {"file": "08-refund-time-limits.md", "title": "Refund time limits"}

Chunk:
  page_content = "Fruit, vegetables, milk, bread, eggs and yogurt: within 1 day of delivery, for damaged, wrong item, missing or expired."
  metadata = {
    "file": "08-refund-time-limits.md",
    "title": "Refund time limits",
    "heading": "Fresh items",
    "source": "Refund time limits › Fresh items"
  }
```

Search result shape (contract section 4):

```python
{
    "found": True,
    "results": [
        {
            "text": "Fruit, vegetables, milk, bread, eggs and yogurt: ...",
            "source": "Refund time limits › Fresh items",
            "file": "08-refund-time-limits.md",
            "score": 0.93,
        }
    ],
    "error": None,
}
```

- Not found / below cutoff: `{"found": False, "results": [], "error": None}`.
- Qdrant failure: `{"found": False, "results": [], "error": "clear message without secrets"}`.
- Current `data/help/` has 20 `.md` pages and 53 `##` sections; all sections are under 800 characters, so a fresh rebuild stores 53 chunks in collection `quickbasket_help`.
- Index data lives only in the Qdrant collection (cloud or local folder from settings); no module-level mutable state and each `HelpSearch` object holds its own client/embeddings/settings.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `load_help_pages(folder="data/help")` in `copilot/knowledge.py` | folder path | One LangChain `Document` per `.md` file (sorted by file name), `page_content` is file text, metadata `file` (file name like `07-refund-policy.md`) and `title` (first `# ` heading text, without `#`); non-`.md` files ignored | K1 |
| `split_pages(pages, max_chars=800)` in `copilot/knowledge.py` | page `Document`s, maximum chunk size | List of chunk `Document`s: split at every `## ` heading, then split any section longer than `max_chars` into chunks of at most 800 characters with a small overlap; metadata `file`, `title`, `heading`, `source` = `"Title › Heading"` | K2 |
| `_split_long_text(text, max_chars, overlap)` (private helper in `copilot/knowledge.py`) | section text, max size, overlap size | List of text pieces each `<= max_chars`, consecutive pieces sharing a small overlapping suffix/prefix, no text lost; short text stays one piece | K2 |
| `_embedding_size(embeddings)` (private helper in `copilot/knowledge.py`) | embeddings object | Length of one embedding from `embeddings.embed_query(...)`, used to create the collection with the right vector size (works with 64-size fakes and real 768-size setup) | K3, K4 |
| `build_index(client, embeddings, collection="quickbasket_help", folder="data/help")` in `copilot/knowledge.py` | Qdrant client, embeddings, collection name, help folder | Delete collection if it exists, create it with the embedding size, store every chunk via `QdrantVectorStore`; return `{"pages": len(pages), "chunks": len(chunks)}` | K2, K3, K4, K5 |
| `HelpSearch(client, embeddings, collection="quickbasket_help", min_score=0.6)` in `copilot/knowledge.py` | Qdrant client, embeddings, collection name, cutoff | Search object holding its own client, embeddings, collection and cutoff; no global state | K6, K7, K8 |
| `HelpSearch.search(query)` in `copilot/knowledge.py` | question text | `{"found": bool, "results": [{"text", "source", "file", "score"}], "error": str or None}`; at most 3 results, best score first; `found` False and `results` empty when best score `< min_score`; catches Qdrant/search exceptions and returns `found` False with clear `error`, no crash | K6, K7, K8 |
| `qdrant_collection()` and `min_score()` in `copilot/config.py` | — (reads settings via existing `_setting`) | Collection name (`quickbasket_help` default) and cutoff number (`0.6` default, safe fallback when invalid) | K4, K7 |
| `rebuild_index` command in `copilot/cli.py` | CLI argument `rebuild-index` | Uses `get_vector_client()`, `get_embeddings()`, `qdrant_collection()` and `build_index(...)`, prints pages and chunks; clear error if config/Qdrant fails, never prints keys | K5 |

## 5. Screens
No web or API screen is added in this feature. The only new user interface is the terminal command:

```text
uv run python -m copilot.cli rebuild-index
```

It rebuilds the help collection and prints a short result such as `Pages: 20` and `Chunks: 53` (exact wording can vary but both numbers are shown). The existing staff chat, logs commands and Phase 1 behavior stay unchanged.

## 6. Test plan
All tests below are in `tests/test_knowledge.py`, use real `data/help/` pages and `tests/fakes.py` (never the real model, never `.env`, never Qdrant Cloud), and use `tmp_path` for a real local Qdrant folder when needed. Cutoff/error cases use small controlled stubs or monkeypatched vector-store calls so scores are exact and no network is used.

| Test name | Checks criterion | Test file |
|---|---|---|
| `test_K1a_loads_20_pages_with_titles` | K1-a: 20 pages, file/title metadata, `08-refund-time-limits.md` title "Refund time limits" | `tests/test_knowledge.py` |
| `test_K1b_only_help_pages_not_staff_policy` | K1-b: only `data/help/` pages loaded, Fresh items from `08-refund-time-limits.md`, `data/policies.md` absent | `tests/test_knowledge.py` |
| `test_K2a_refund_time_limits_chunks_metadata` | K2-a: 4 chunks for `08-refund-time-limits.md`, headings/source/file/title and Fresh items text | `tests/test_knowledge.py` |
| `test_K2b_office_orders_single_chunk` | K2-b: single heading page `18-office-and-bulk-orders.md` gives one chunk with exact source and text | `tests/test_knowledge.py` |
| `test_K2c_long_section_split_max_800_with_overlap` | K2-c: >800-char section split into <=800-char chunks with overlap and no text lost | `tests/test_knowledge.py` |
| `test_K3a_chunk_embedding_has_configured_size` | K3-a: collection vector size follows embeddings (64 with fakes, 768 with real setup config) | `tests/test_knowledge.py` |
| `test_K3b_search_uses_same_embeddings_and_finds_fresh_items` | K3-b: "Can I return milk after 2 days?" finds Fresh items using same embeddings object | `tests/test_knowledge.py` |
| `test_K4a_local_folder_stores_chunks_in_collection` | K4-a: local Qdrant folder stores all 53 chunks including "Approved refunds reach you in 3 to 5 working days..." in `quickbasket_help` | `tests/test_knowledge.py` |
| `test_K4b_cloud_settings_use_cloud_collection` | K4-b: cloud URL/key settings select cloud Qdrant client instead of local folder | `tests/test_knowledge.py` |
| `test_K5a_rebuild_prints_20_pages_53_chunks` | K5-a: rebuild deletes/recreates collection and CLI prints 20 pages and 53 chunks for current data | `tests/test_knowledge.py` |
| `test_K5b_rebuild_twice_no_duplicates` | K5-b: running rebuild twice prints 20/53 both times and collection still has 53 points, not 106 | `tests/test_knowledge.py` |
| `test_K6a_search_exact_text_best_first_with_fields` | K6-a: exact Delivery fee text gives <=3 results best first with text/source/score, source "Delivery times and fees › Delivery fee", top score near 1 | `tests/test_knowledge.py` |
| `test_K6b_delivery_fee_question_finds_source` | K6-b: "How much is the delivery fee?" returns ordered results with fields and that source among 3 | `tests/test_knowledge.py` |
| `test_K7a_below_cutoff_returns_not_found` | K7-a: unrelated question with best score 0.2 below cutoff 0.6 returns found False, empty results | `tests/test_knowledge.py` |
| `test_K7b_score_equal_cutoff_found_and_below_not` | K7-b: score 0.6 is found; score 0.59 is not found with empty results | `tests/test_knowledge.py` |
| `test_K8a_unreachable_search_returns_error_no_crash` | K8-a: unreachable Qdrant on "Do you deliver to Clifton?" returns found False, empty results, clear error, no exception | `tests/test_knowledge.py` |
| `test_K8b_missing_collection_returns_error_no_crash` | K8-b: missing/deleted collection returns found False, clear error, no crash | `tests/test_knowledge.py` |

## 7. Risks
- **Chunk boundary and overlap bugs:** reading characters wrong can drop text, exceed 800 characters, or loop forever. Test K2-c uses a long section and checks every chunk <= 800, overlap exists, and joined/reassembled text contains all original words; K2-a/K2-b check real pages.
- **Hard-coded embedding size:** default is 768 but tests use 64-size fake embeddings and backup can be 384. `build_index` learns the size from the embeddings object (K3-a); a hard-coded 768 would fail collection creation with fakes.
- **Qdrant score direction:** cosine distance vs similarity can be inverted, making weak matches look strong or exact matches score low. Verify with K6-a (exact text score near 1) and K7-a/K7-b (0.2/0.59 below, 0.6 found); use cosine distance with the score converted to similarity before comparing `min_score`.
- **Cutoff boundary:** "below" means `<`; 0.6 must be found and 0.59 not found. K7-b uses exact controlled scores so rounding cannot hide an off-by-one.
- **Rebuild duplicates or stale chunks:** not deleting the old collection leaves duplicates or old pages. K5-b rebuilds twice and checks 53 points, not 106, after delete-and-create.
- **Qdrant outages and missing collections:** building a vector store or searching a deleted collection can raise; `HelpSearch.search` must catch failures and return a clear `error` with no secret/API key text (K8-a/K8-b), and the CLI must catch rebuild errors cleanly.
- **Local Qdrant folder locks and clean workspace:** on Windows the local Qdrant SQLite handle can keep old collection files alive during delete, so rebuilds must close/replace the old collection cleanly and K5-b checks a temporary local folder still has 53 points after two rebuilds. Tests use `tmp_path` or in-memory clients; `qdrant_data/` and `db/` are gitignored (setup P5). The live rebuild task uses the configured local folder and must not commit it.
- **Module-level state and hidden contract names:** no shared globals; every `HelpSearch` uses the client/embeddings passed to it. Keep exact function/class names, defaults and return keys from contract section 4 so hidden tests and Feature 5 can use them.
- **Quota during live check:** only the manual rebuild task calls the real embedding model; all pytest tests stay offline and use `fake_embeddings()`. Never log or print the API key.
