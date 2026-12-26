def pytest_addoption(parser):
    parser.addoption("--save-picks", action="store_true", help="추천 기준 결과(tests/data/recommend.json)를 지금 결과로 바꿈")
