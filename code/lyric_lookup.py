"""Shared exclusions for version-sensitive matching."""
import re
VERSION=re.compile(r'伴奏|干声|纯音乐|钢琴版|器乐|交响版|联唱|串烧|加速|加快|加慢|减速|变速|混音|升调|降调|混搭|整轨|慢摇|无人声|音乐盒|instrumental|karaoke|acapella|mashup|sped up|slowed|(?<![A-Za-z])(?:DJ|remix|piano|medley)(?![a-zA-Z])',re.I)
SPECIAL=re.compile(r'现场|演唱会|音乐会|尊享会|翻唱|改编版|重制|不插电|(?<![a-z])(?:live|cover|demo|acoustic|remaster(?:ed)?)(?![a-z])',re.I)
