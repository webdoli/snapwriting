"""'스냅라이팅'의 서버 쪽 코드.

파일별 역할
- config.py  : 설정값과 환경변수
- schemas.py : 주고받는 자료의 모양(발췌, 리뷰, 채점 요청)
- ocr.py     : 사진에서 글자를 읽는다 (Windows에 들어 있는 문자 인식)
- gemma.py   : 내 컴퓨터에서 도는 AI 모델 Gemma를 부른다 (Ollama, 무료)
- claude.py  : Claude API를 부른다 (해설을 한 번 더 물어볼 때만, 유료)
- prompts.py : 모델에게 보내는 글(프롬프트)
- editor.py  : 편집자 에이전트. 찍은 글을 저자가 말하듯 요약하고 영어로 옮긴다
- teacher.py : 선생님 에이전트. 영작을 채점하고 문법을 설명한다
- grammar.py : 문법 카드를 검색한다 (RAG의 '검색' 부분)
- checks.py  : 모델 없이 규칙으로 검사하고 견준다
- store.py   : 토픽을 파일로 저장한다
"""
