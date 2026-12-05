#!/usr/bin/env python3
"""检查一段可投喂的七栏纯文本（含 V4.0 实战质量提示）。"""
import argparse
import re
from decimal import Decimal

from segment_constraints import check_constraints, load_constraints
from prompt_checks import BRACES, load_dialogue, positive_seconds, prompt, read_text, report

NOISE_PATTERNS = (
    (re.compile(r"不取出|不打开|不拔出|不拨打电话|留在(?:原有)?口袋内"), "画外不出镜道具（建议移至段外台账）"),
    (re.compile(r"裁掉[^。！？\n]{0,8}仍在原位|画外[^。！？\n]{0,8}能听见"), "不可渲染的画外解说"),
    (re.compile(r"钢琴|小提琴|大提琴|吉他|萨克斯|架子鼓|交响乐"), "具体乐器词（可能触发平台音频拦截）"),
    (re.compile(r"微微挑眉|轻轻挑眉|闭眼轻笑|闭眼抿嘴|机械挑眉"), "AI 机械微表情套话（建议改为具体剧情刺激下的自然行为）"),
)


def check_v4_quality(text, shots):
    """V4.0 实战质量观察项（以提示形式输出，不破坏原有硬性校验契约）。"""
    notes = []
    char_count = len(text.strip())
    if char_count > 7500:
        notes.append(f"V4.0提示：正文 {char_count} 字，偏长（建议 3,500–6,000 字），请核查是否有重复走位或画外解说。")
    elif char_count < 2000:
        notes.append(f"V4.0提示：正文仅 {char_count} 字，可能偏薄（精品高细节段建议 3,500–6,000 字）。")

    en_words = []
    for m in BRACES.finditer(text):
        en_words.extend(re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", m.group(1)))
    if en_words:
        if len(en_words) > 55:
            notes.append(f"V4.0提示：英文对白共 {len(en_words)} 词，超过 55 词建议上限，请复核是否挤压反应镜与钩子时长。")
        if "英语" not in text:
            notes.append("V4.0提示：含英文对白但未显式标注“使用英语”，建议在说话人括号中注明。")
        if "闭口" not in text:
            notes.append("V4.0提示：含对白但未见“闭口”提示，多人同框或跨镜听者镜建议写明其余在场者自然闭口聆听。")

    short_dense = []
    for shot in shots:
        dur = shot.end - shot.start
        body_len = sum(len(line) for _, line in shot.lines)
        if dur < Decimal("1.5"):
            short_dense.append(f"镜{shot.number:02d}({dur}秒<1.5秒)")
        elif dur < Decimal("2.0") and body_len > 260:
            short_dense.append(f"镜{shot.number:02d}({dur}秒/{body_len}字)")
    if short_dense:
        notes.append("V4.0提示：以下短镜时长较紧，请核查是否塞入过多动作相位：" + "、".join(short_dense) + "。")

    for pattern, label in NOISE_PATTERNS:
        hits = pattern.findall(text)
        if hits:
            sample = "、".join(dict.fromkeys(hits[:3]))
            notes.append(f"V4.0提示：检出{label}（如“{sample}”），建议改写为正面可见状态或移出正文。")

    return notes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", help="一段 UTF-8 七栏纯文本")
    parser.add_argument("--duration", type=positive_seconds, default=Decimal(30), help="本次要求的秒数，默认 30")
    parser.add_argument("--shots", type=int, help="仅在本次锁定镜数时指定")
    parser.add_argument("--dialogue", help="独立原稿的起音清单 JSON；无对白段可传 [] 文件")
    parser.add_argument("--allow-equipment", action="append", default=[], metavar="剧情设备词",
                        help="原稿要求的单个戏用实体词，设备登记在道具，剧中摄影人员登记在人设，可重复指定")
    parser.add_argument("--constraints", help="独立的本段资产文字引用与逐字禁项 JSON")
    parser.add_argument("--segment", help="待审集段标识，与约束来源独立提供")
    parser.add_argument("--formal", action="store_true", help="要求已传入独立对白清单和单段约束清单")
    args = parser.parse_args()
    if args.formal and (not args.dialogue or not args.constraints):
        parser.error("--formal 须显式提供 --dialogue 和 --constraints，缺项不能作硬性通过")
    if args.constraints and not args.segment:
        parser.error("使用 --constraints 须同时以 --segment 指定本次委托集段")
    try:
        source = load_dialogue(args.dialogue) if args.dialogue else None
        text = read_text(args.file)
        shots, errors, notes = prompt(text, args.duration, args.shots, source, args.allow_equipment)
        if args.constraints:
            contract = load_constraints(args.constraints, args.segment)
            issues, observations = check_constraints(text, contract)
            errors.extend(issues)
            notes.extend(observations)
        else:
            notes.append("未提供单段约束清单，资产文字引用及指定逐字禁项待核。")
        notes.extend(check_v4_quality(text, shots))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"无法读取输入  {exc}\n")
    if not errors:
        print(f"已核  七栏，{len(shots)} 镜，{args.duration} 秒。")
    return report(errors, notes)


if __name__ == "__main__":
    raise SystemExit(main())
