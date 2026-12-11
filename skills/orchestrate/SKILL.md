---
name: orchestrate
description: 作業の進行管理の入口。担当準備・稼働確認・伝言と、分担・委譲から検証・統合までを扱う。
disable-model-invocation: true
---

# Orchestrate

依頼が担当準備・稼働確認・伝言だけなら、結果を報告して完了する。進行管理を依頼されたら、分担と委譲から検証と統合まで進める。依頼があれば Goal で追う。

共通版の配布後は、作業管理の入口を `orchestrate` に揃える（`conductor` を廃止）。
