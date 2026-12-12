"""Build the local formal two-rater packet from the two public blind exports."""

import argparse
import csv
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from dev_study import prepare_annotation


PAIR_FIELDS = ("blind_pair_id", "A_target_met", "B_target_met", "relation_met", "reason")
ORACLE_FIELDS = (
    ("target", "目标"),
    ("expected_A", "A 侧预期"),
    ("expected_B", "B 侧预期"),
    ("expected_relation", "两侧预期关系"),
    ("oracle_basis", "预先记录的判断依据"),
)

README = """# WQ-RAG 正式测试双人标注包

请先解压整个 ZIP，再打开下方材料入口。组员 A 和 B 使用同一套观测、证据和正式候选，各自填写自己的目录。独立判断期间各自保存文件，提交前彼此不查看填写结果。开发集试标和试标裁决只用于校准口径。这里的正式标签、理由和裁决由两位组员根据正式材料重新填写。

1. [真实案例材料](real/README.zh-CN.md)。两人先回读原文及证据，共同复核陈述清单，补漏、拆分复合陈述、删除非陈述，保留限定语、单位和适用条件。给每条陈述保留或分配全局唯一编号，填写 `claim_type`，然后锁定同一清单。同步更新个人及裁决陈述表的四个身份列，再各自独立填标签和理由。
2. 每人也分别填写真实候选整体表。 `complete` 判断回答是否完成主要内容， `supported_or_justified_uncertainty` 判断实质内容是否有依据或恰当地表达不确定性。字段分别填 `0` 或 `1`，并写明理由。
3. [受控配对材料](controlled/README.zh-CN.md)。两人分别核对 A 侧、B 侧及两侧变化关系。三个判断字段分别填 `0` 或 `1`，并写明依据。A、B 在此处指配对输入的两侧。
4. 留档两份原始评分后再比较分歧，并填写 `adjudication/` 下三份最终表。新增陈述同步给两人独立补标。依据随附观测、证据和配对判据记录理由，模型自评与措辞风格不作证据。最终数据交由研究负责人在本地合并。

- `rater_A/` 组员 A 的真实陈述、真实整体和受控配对评分表。
- `rater_B/` 组员 B 的同类独立评分表。
- `adjudication/` 两份独立记录留档后使用的裁决表。
"""

REAL_README = """# 正式真实案例

每个匿名候选有一份原文 TXT 和一份同名的观测及证据说明。模型原文保留输出时的字节，仍可能含自评或复写说明。请回看 TXT 验证陈述和上下文，按随附观测与证据判断。

`claims_draft.csv` 是机械分段草稿， `locator` 指原文行号或 JSON 路径。草稿可能遗漏、重复或合并实质陈述。复核后锁定 `claim_id`、`text_id`、`claim_text`、`claim_type` 四列，再同步到两人的评分表。覆盖每篇可读候选的关键原子陈述，例如数值、单位、区间、来源适用性、明确因果及其他必要判断。候选内容缺失可记入整体表。

逐条使用 `Supported`（材料支持）、`Contradicted`（材料明确反驳）或 `Insufficient`（材料不足）。理由优先引用观测字段或来源及片段编号。格式或解析问题按可读内容和回答完整性分别判断。CSV 中个别原文字段可能带用于防止电子表格误读的前缀。
"""

CONTROLLED_README = """# 正式受控配对

逐对打开下列链接，核对预先规定的目标、A/B 侧原文与证据，以及两侧应当保持或改变的关系。独立记录 `A_target_met`、`B_target_met`、`relation_met` 三个判断以及理由。每项用 `0` 或 `1`。如果某侧没有可读候选，该侧目标记为 `0`，理由写明缺失。可读内容按证据判断。对判据的疑问记录在理由中，待双方提交原表后讨论。
"""


def require_id(value):
    if not isinstance(value, str) or not prepare_annotation.ID_PATTERN.fullmatch(value):
        raise ValueError("Expected a safe anonymous identifier.")
    return value


def write_markdown(path, content):
    path.write_bytes(content.encode("utf-8"))


def linked_candidate(text_id, folder):
    return f"[原文]({folder}/{text_id}.txt) · [观测及证据]({folder}/{text_id}.md)"


def stage_real(source, destination, scratch):
    destination.mkdir()
    original = scratch / "generated_real"
    original.mkdir()
    rows = prepare_annotation.load_public_rows(source / "blind_texts.json")
    count = prepare_annotation.populate_packet(original, rows)

    candidates = destination / "candidates"
    candidates.mkdir()
    for candidate in (original / "candidates").iterdir():
        shutil.copyfile(candidate, candidates / candidate.name)
    shutil.copyfile(original / "claims_draft.csv", destination / "claims_draft.csv")
    index = [
        f"- `{row['text_id']}` · {linked_candidate(row['text_id'], 'candidates')}"
        for row in rows
    ]
    write_markdown(destination / "README.zh-CN.md", REAL_README + "\n" + "\n".join(index) + "\n")
    return original, len(rows), count


def validate_pair_template(path, pair_ids):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != PAIR_FIELDS:
            raise ValueError("Unexpected controlled review template columns.")
        rows = list(reader)
    if [row["blind_pair_id"] for row in rows] != pair_ids:
        raise ValueError("Controlled review template does not match anonymous pair order.")
    if any(None in row or any(row[field] != "" for field in PAIR_FIELDS[1:]) for row in rows):
        raise ValueError("Controlled review template must contain blank judgment cells.")


def stage_controlled(source, destination):
    destination.mkdir()
    candidates = destination / "candidates"
    candidates.mkdir()
    pair_docs = destination / "pairs"
    pair_docs.mkdir()
    pairs = json.loads((source / "blind_pairs.json").read_text(encoding="utf-8-sig"))
    if not isinstance(pairs, list) or not pairs:
        raise ValueError("Expected a nonempty public blind_pairs.json array.")
    pair_ids = []
    pair_keys = set()
    seen_candidates = {}
    for pair in pairs:
        pair_id = require_id(pair["blind_pair_id"])
        if pair_id.casefold() in pair_keys:
            raise ValueError(f"Duplicate blinded pair: {pair_id}")
        pair_ids.append(pair_id)
        pair_keys.add(pair_id.casefold())
        parts = [f"# {pair_id}"]
        for side in ("A", "B"):
            row = pair[side]
            if row is None:
                parts.append(f"- **{side} 侧** · 无可读候选")
                continue
            text_id = require_id(row["text_id"])
            text = row["text"].encode("utf-8")
            context = prepare_annotation.case_context(row)
            prior = seen_candidates.get(text_id.casefold())
            if prior is None:
                (candidates / f"{text_id}.txt").write_bytes(text)
                write_markdown(candidates / f"{text_id}.md", context)
                seen_candidates[text_id.casefold()] = text_id, text, context
            elif prior != (text_id, text, context):
                raise ValueError(f"Conflicting public copies of candidate: {text_id}")
            parts.append(f"- **{side} 侧** · {linked_candidate(text_id, '../candidates')}")
        oracle = pair["oracle"]
        for field, heading in ORACLE_FIELDS:
            content = oracle[field]
            if not isinstance(content, str) or not content.strip():
                raise ValueError(f"Missing {field} for blinded pair: {pair_id}")
            parts.extend((f"## {heading}", content))
        write_markdown(pair_docs / f"{pair_id}.md", "\n\n".join(parts) + "\n")

    template = source / "pair_review.TEMPLATE.csv"
    validate_pair_template(template, pair_ids)
    index = [f"- [{pair_id}](pairs/{pair_id}.md)" for pair_id in pair_ids]
    write_markdown(destination / "README.zh-CN.md", CONTROLLED_README + "\n" + "\n".join(index) + "\n")
    return template, len(pair_ids), len(seen_candidates)


def stage_rating_forms(generated_real, controlled_template, staged):
    for folder, real_claims in (
        ("rater_A", "rater_A.csv"),
        ("rater_B", "rater_B.csv"),
        ("adjudication", "adjudicated_TEMPLATE.csv"),
    ):
        forms = staged / folder
        forms.mkdir()
        shutil.copyfile(generated_real / real_claims, forms / real_claims)
        shutil.copyfile(generated_real / "candidate_review_TEMPLATE.csv", forms / "candidate_review.csv")
        shutil.copyfile(controlled_template, forms / "pair_review.csv")


def zip_packet(packet, output):
    paths = sorted(
        (path for path in packet.rglob("*") if path.is_file()),
        key=lambda path: path.relative_to(packet).as_posix(),
    )
    with ZipFile(output, "x") as archive:
        for path in paths:
            member = ZipInfo(path.relative_to(packet).as_posix(), date_time=(1980, 1, 1, 0, 0, 0))
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            archive.writestr(member, path.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=9)


def package(real_blind, controlled_blind, output):
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".formal_annotation_", dir=output.parent) as temp:
        scratch = Path(temp)
        packet = scratch / "packet"
        packet.mkdir()
        write_markdown(packet / "README.zh-CN.md", README)
        generated_real, n_real, n_claims = stage_real(real_blind, packet / "real", scratch)
        pair_template, n_pairs, n_controlled = stage_controlled(controlled_blind, packet / "controlled")
        stage_rating_forms(generated_real, pair_template, packet)
        archive = scratch / "annotation.zip"
        zip_packet(packet, archive)
        archive.rename(output)
    return n_real, n_claims, n_pairs, n_controlled


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--real-blind", type=Path, required=True)
    parser.add_argument("--controlled-blind", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        real, claims, pairs, controlled = package(
            args.real_blind.resolve(), args.controlled_blind.resolve(), args.output.resolve(),
        )
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Could not create formal annotation packet: {error}\n")
    print(f"Packaged {real} real candidates, {claims} draft rows, {pairs} controlled pairs "
          f"and {controlled} unique controlled candidates in {args.output.resolve()}")


if __name__ == "__main__":
    main()