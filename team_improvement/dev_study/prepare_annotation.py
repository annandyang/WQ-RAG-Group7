"""Prepare a human development annotation packet from wqverify's public blind JSON."""

import argparse
import csv
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory


ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}\Z")
JSON_START = re.compile(r"(?m)^[ \t]*(?=[{\[])")
FENCE = re.compile(r"(?m)^\s*(?:```|~~~)(?:json)?[ \t]*$")
INTRO = re.compile(r"(?i)^Here is the .*?(?:JSON(?: object)?|diagnosis)(?:[^:]*):$")
META = re.compile(
    r"(?i)^(?:I (?:also )?(?:fixed|removed|added) |The corrected JSON |"
    r"Note that I(?:'ve| have| added) |\* (?:Adding the |Preserving all ))"
)
DIAGNOSTIC_TAIL = re.compile(r'^\s*,\s*"(?:issues|verifier_report|validation_report)"\s*:\s*')
DIAGNOSTICS = {
    "auto_status", "issues", "verifier_report", "validation_report", "feedback",
    "pipeline_status", "private_mapping", "full_prompt", "prompt",
}
CLAIM_FIELDS = ("claim_id", "text_id", "claim_text", "claim_type")
RATER_FIELDS = (*CLAIM_FIELDS, "label", "reason")
REVIEW_FIELDS = ("text_id", "complete", "supported_or_justified_uncertainty", "reason")
OBS_FIELDS = ("parameter", "value", "unit", "z", "mean", "std", "unit_invalid")
RULE_FIELDS = (
    "rule_id", "parameter", "unit", "purpose", "water_body", "jurisdiction", "stations",
    "valid_from", "valid_to", "applicability", "lower", "upper", "lower_closed",
    "upper_closed", "source_id", "chunk_id", "exact_quote",
)

README = """# WQ-RAG 开发集双人标注

`candidates/<text_id>.txt` 保存模型原始输出，`candidates/<text_id>.md` 提供同一候选的观测、检测器输入和检索证据。站点和时间用于核对事实。片段可按 `source_id` 和 `chunk_id` 定位。检测器分数属于本例的数值输入。

1. 两人先一起核对 `claims_draft.csv`，逐篇回读候选与证据，补漏、删去非陈述、拆分复合陈述，保持条件词、单位和引用范围。覆盖关键数值、单位、区间、引用适用性、明确因果及其他实质陈述。给每条保留或分配全局唯一的 `claim_id`，填写 `claim_type`，再锁定两人共用的清单。 `locator` 是行号或 JSON 路径。向项目的 `wqverify claim-templates` 提交锁定清单时，只保留 `claim_id`、`text_id`、`claim_text`、`claim_type` 四列，即可重新生成两份评分表与裁决表。
2. 组员 A 与 B 各自填写一份评分表及一份 `candidate_review_TEMPLATE.csv` 副本，独立判断且填写理由。陈述标签用 `Supported`（证据支持）、`Contradicted`（证据明确反驳）、`Insufficient`（材料不足以判断）。理由优先写观测字段或证据片段编号。候选两个字段填 `0` 或 `1`，分别判断整体完整性以及陈述是否有支持或恰当地表达了不确定性。可读陈述按内容判断。缺失的内容在整体表记录。
3. 两人提交并留档原始独立表后，再比较分歧，依据证据完成 `adjudicated_TEMPLATE.csv` 和一份最终候选完整性表。发现漏项时同步更新清单并独立补标，然后裁决。

机械分段可能遗漏、重复或合并陈述。结构化行按 JSON 字段提取，数字排版可能不同。评分表初始沿用草稿行，因此复核清单后需要同步重建。CSV 中以公式触发字符开头的内容可能带电子表格保护前缀，原文以 TXT 为准。输出文风和模型自述可能透露来源，也可能回显诊断。标注依据随附观测和证据，忽略模型自评及对自身修改过程的描述。全部标签、理由和完整性判断由组员填写。本包用于开发流程试标，不能据此报告正式测试准确率。
"""


def json_text(value, *, indent=None):
    return json.dumps(value, ensure_ascii=False, indent=indent, allow_nan=False)


def select_fields(record, fields):
    return {key: record[key] for key in fields if key in record}


def without_diagnostics(value):
    if isinstance(value, dict):
        return {
            key: without_diagnostics(item)
            for key, item in value.items()
            if key.casefold() not in DIAGNOSTICS
            and not (key.casefold() == "report" and isinstance(item, dict))
        }
    if isinstance(value, list):
        return [without_diagnostics(item) for item in value]
    return value


def clean_csv_value(value):
    # Keep formula-looking source text passive when reviewers open a CSV in Excel.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: clean_csv_value(row.get(key, "")) for key in fields})


def prose_segments(text, first_line=1):
    for number, line in enumerate(text.splitlines(), start=first_line):
        segment = re.sub(r"^\s*(?:[-*+]\s+|#{1,6}\s+)", "", line).strip()
        if (
            not any(char.isalnum() for char in segment)
            or FENCE.fullmatch(segment)
            or INTRO.fullmatch(segment)
            or META.match(line.strip())
            or segment.endswith((":", "："))
        ):
            continue
        for sentence in re.split(r"(?<=[。！？])\s*|(?<=[.!?])\s+(?=[A-Z0-9“\"'])", segment):
            if sentence.strip():
                yield f"L{number}", sentence.strip()


def structured_segments(value, path="$"):
    if isinstance(value, dict):
        for key, item in value.items():
            child_path = f"{path}.{key}" if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) else f"{path}[{json_text(key)}]"
            if key in {"obs", "observations", "refs", "rules"} and isinstance(item, list):
                for index, entry in enumerate(item):
                    row_path = f"{child_path}[{index}]"
                    if isinstance(entry, dict):
                        fields = {name: sub for name, sub in entry.items() if name != "refs"}
                        if fields:
                            yield row_path, json_text(fields)
                        for refs_path, refs in structured_segments({"refs": entry.get("refs", [])}, row_path):
                            yield refs_path, refs
                    else:
                        yield row_path, json_text(entry)
            elif key == "citations" and isinstance(item, list):
                for index, citation in enumerate(item):
                    yield f"{child_path}[{index}]", json_text(citation)
            elif key == "text" and isinstance(item, str):
                for _, sentence in prose_segments(item):
                    yield child_path, sentence
            elif isinstance(item, (dict, list)):
                yield from structured_segments(item, child_path)
            else:
                yield child_path, f"{json_text(key)}: {json_text(item)}"
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from structured_segments(item, f"{path}[{index}]")
    else:
        yield path, json_text(value)


def candidate_segments(text):
    decoder = json.JSONDecoder()
    match = JSON_START.search(text)
    if match is None:
        yield from prose_segments(text)
        return
    try:
        structure, end = decoder.raw_decode(text, match.end())
    except json.JSONDecodeError:
        yield from prose_segments(text)
        return
    yield from prose_segments(text[: match.end()])
    yield from structured_segments(without_diagnostics(structure))
    tail = text[end:]
    if ending := DIAGNOSTIC_TAIL.match(tail):
        try:
            _, tail_end = decoder.raw_decode(tail, ending.end())
        except json.JSONDecodeError:
            return
        tail = "\n" * tail[:tail_end].count("\n") + tail[tail_end:]
    yield from prose_segments(tail, text.count("\n", 0, end) + 1)


def code_block(text, language=""):
    fence_length = max((len(match.group()) for match in re.finditer(r"~+", text)), default=2) + 1
    fence = "~" * max(3, fence_length)
    return f"{fence}{language}\n{text}\n{fence}"


def case_context(row):
    facts = {
        **select_fields(row, ("station_id", "timestamp")),
        "detector": select_fields(row["detector"], ("score", "threshold", "severity")),
        "observations": [select_fields(obs, OBS_FIELDS) for obs in row["observations"]],
        "rules": [select_fields(rule, RULE_FIELDS) for rule in row["rules"]],
    }
    parts = [
        f"# {row['text_id']}",
        f"[打开候选原文]({row['text_id']}.txt)",
        "## 本例观测和适用参考",
        code_block(json_text(facts, indent=2), "json"),
        "## 随附证据片段",
    ]
    if not row["evidence"]:
        parts.append("该候选没有随附检索片段。")
    for index, evidence in enumerate(row["evidence"], start=1):
        locator = select_fields(evidence, ("source_id", "chunk_id"))
        locator.update(select_fields(evidence.get("metadata") or {}, ("page_label", "page", "title")))
        parts.append(f"### 片段 {index}")
        parts.append(code_block(json_text(locator, indent=2), "json"))
        parts.append(code_block(evidence["text"], "text"))
    return "\n\n".join(parts) + "\n"


def load_public_rows(path):
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty public blind_texts.json array.")
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Every blinded candidate must be a JSON object.")
        candidate_id = row.get("text_id")
        if not isinstance(candidate_id, str) or not ID_PATTERN.fullmatch(candidate_id):
            raise ValueError("Missing or invalid blinded text_id.")
        if candidate_id.casefold() in seen:
            raise ValueError(f"Duplicate blinded text_id: {candidate_id}")
        seen.add(candidate_id.casefold())
        for field, expected in (
            ("text", str), ("station_id", str), ("timestamp", str), ("detector", dict),
            ("observations", list), ("rules", list), ("evidence", list),
        ):
            if not isinstance(row.get(field), expected):
                raise ValueError(f"{candidate_id}: expected {expected.__name__} for {field}.")
    return rows


def populate_packet(folder, rows):
    candidates = folder / "candidates"
    candidates.mkdir()
    claims = []
    links = []
    for row in rows:
        text_id = row["text_id"]
        (candidates / f"{text_id}.txt").write_bytes(row["text"].encode("utf-8"))
        (candidates / f"{text_id}.md").write_bytes(case_context(row).encode("utf-8"))
        links.append(f"- [{text_id} · 观测和证据](candidates/{text_id}.md)")
        for sequence, (locator, segment) in enumerate(candidate_segments(row["text"]), start=1):
            claims.append({
                "claim_id": f"{text_id}-{sequence:03d}", "text_id": text_id,
                "claim_text": segment, "locator": locator,
            })
    write_csv(folder / "claims_draft.csv", (*CLAIM_FIELDS, "locator"), claims)
    for name in ("rater_A.csv", "rater_B.csv", "adjudicated_TEMPLATE.csv"):
        write_csv(folder / name, RATER_FIELDS, claims)
    write_csv(folder / "candidate_review_TEMPLATE.csv", REVIEW_FIELDS, ({"text_id": row["text_id"]} for row in rows))
    readme = README + "\n## 候选索引\n\n" + "\n".join(links) + "\n"
    (folder / "README.zh-CN.md").write_bytes(readme.encode("utf-8"))
    return len(claims)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Public blind_texts.json")
    parser.add_argument("--output", type=Path, required=True, help="New packet directory")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error(f"Output already exists: {output}")
    try:
        rows = load_public_rows(args.input)
        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".rater_packet_", dir=output.parent) as scratch:
            packet = Path(scratch) / "packet"
            packet.mkdir()
            claim_count = populate_packet(packet, rows)
            packet.rename(output)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"Could not create packet: {error}\n")
    print(f"Prepared {len(rows)} candidates and {claim_count} draft segments in {output}")


if __name__ == "__main__":
    main()