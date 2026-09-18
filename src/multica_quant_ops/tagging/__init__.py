"""자산 라벨 — 이 시스템이 다루는 데이터에 의미를 붙이고 구분하는 원장.

기존 원장들은 축마다 하나씩 흩어져 있다: terms.json(이름), decision_roles.json(소유권),
layer_graph.json(계보), MANIFEST.csv(생존성), sla.json(신선도). 이 패키지는 그 축들을
자산 하나에 묶어 `ops/ledgers/assets.jsonl`로 적는다.

설계 문서는 docs/TAG_ARCHITECTURE.md에 있다.
"""
