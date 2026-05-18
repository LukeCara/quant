# CLAUDE.md

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

## 5. 文档迭代节点

在以下节点，**主动询问用户**是否需要更新 `README/README_<MMDD>.md`（`MMDD` 为当日月日，例如 `README_0517.md`）：

**触发节点：**
- 完成对 `quant/` 下源代码的修改后
- 修改 `config.yaml` / `pyproject.toml` / `.env.example` 等配置文件后
- 用户标记某项工作"完成"或"告一段落"时

**询问方式：**
一句话提示，例如："本次改动是否需要同步更新 `README/README_<MMDD>.md`？"
- 用户回答"要 / 是 / yes / 更新" → 执行更新
- 用户回答"不要 / 否 / no / 跳过" → 跳过，本次会话内不再追问
- 用户未明确表态 → 默认跳过，不要自行决定

**更新规则（用户同意后）：**
- 文件名：`README/README_<MMDD>.md`
- 内容：完整代码框架快照 + 顶部 Changelog（追加本次变更摘要）
- 同一天多次触发：覆盖同一文件，顶部 Changelog 累加条目（保持时间倒序）
- 模板参照 `README/` 目录下最近一份 `README_*.md`

**不要：**
- 不要在每次小改动后都主动写入文件 —— 只**询问**
- 不要在用户未表态时自行决定写或不写
- 不要修改历史日期的 README 文件

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.