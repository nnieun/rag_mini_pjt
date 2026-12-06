# 0005. 조문 참조 관계는 그래프 DB 없이 청크에서 계산

- 상태: 채택 (M3 #31, M4 #44)

## 맥락

"제43조(과태료)는 제36조를 인용한다" 같은 관계를 검색 보강과 시각화에 쓰고 싶었다. 법 하나의 관계는 수십 개 수준이다.

## 결정

- 색인할 때 청크 본문에서 같은 법의 "제n조(의m)(제k항)" 인용을 정규식으로 뽑아 청크 payload(`references`)와 `article_references` 테이블에 저장한다. 외부 법률 인용(「…」 제n조…)은 제외한다.
- 실행 중에는 retriever가 이미 들고 있는 청크로 `ReferenceGraph`를 한 번 만들어 캐시한다.
- 노출: 에이전트·MCP 도구 `GetRelatedArticles`, API `GET /law/references/graph`, 프론트 "조문 관계" 탭.

## 결과

- 추가 인프라 없이 AI 기본법에서 연결된 조문 24개, 참조 23개를 얻는다.
- 여러 법령, 개정 이력을 다루게 되면 `article_references`에 law_version이 있으므로 그대로 확장하고, 규모가 커질 때 그래프 DB를 다시 검토한다.
