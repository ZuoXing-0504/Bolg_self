"""Read-only Aho-Corasick matcher shared by Waitress threads."""
from collections import deque
from functools import lru_cache
from importlib.resources import files
import re
import unicodedata

# Use OpenCC's per-character table for linear work even on large submissions.
with files("opencc").joinpath("dictionary/TSCharacters.txt").open(encoding="utf-8") as src:
    TABLE = str.maketrans({line.split()[0]:line.split()[1] for line in src if len(line.split())>=2})

PATTERNS = {
    "手机号":re.compile(r"(?<!\d)1[3-9](?:[ -]?\d){9}(?!\d)"),
    "邮箱":re.compile(r"[\w.+-]{1,64}@[\w.-]{1,120}\.[a-z]{2,}"),
    "身份证号":re.compile(r"(?<!\d)\d{17}[\dx](?!\d)"),
    "外链":re.compile(r"https?://[^\s<>]+"),
    "重复字符":re.compile(r"(\S)\1{9}"),
}
INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")
SEPARATORS = re.compile(r"[\W_]+")
REPEATS = re.compile(r"(.)\1+")
URL = re.compile(r"https?://([a-z0-9.-]+)(?=[/\s?#]|$)")


def normalize(value):
    return INVISIBLE.sub("",unicodedata.normalize("NFKC",value).casefold()).translate(TABLE).strip()


def compact(text):
    return SEPARATORS.sub("",text)


@lru_cache(maxsize=4096)
def syllable(char):
    if not "\u3400"<=char<="\u9fff":
        return char
    from pypinyin import lazy_pinyin
    return lazy_pinyin(char)[0]


def phonetic(text):
    return "".join(map(syllable,text))


class Trie:
    def __init__(self):
        self.edges = [{}]
        self.output = [[]]
        self.fail = [0]

    def add(self,word,key):
        if not word:
            return
        node = 0
        for ch in word:
            if ch not in self.edges[node]:
                self.edges[node][ch] = len(self.edges)
                self.edges.append({})
                self.output.append([])
                self.fail.append(0)
            node = self.edges[node][ch]
        self.output[node].append(key)

    def compile(self):
        queue = deque(self.edges[0].values())
        while queue:
            node = queue.popleft()
            for ch,nxt in self.edges[node].items():
                queue.append(nxt)
                back = self.fail[node]
                while back and ch not in self.edges[back]:
                    back = self.fail[back]
                self.fail[nxt] = self.edges[back].get(ch,0)
                self.output[nxt].extend(self.output[self.fail[nxt]])

    def find(self,text):
        node = 0
        hits = set()
        for ch in text:
            while node and ch not in self.edges[node]:
                node = self.fail[node]
            node = self.edges[node].get(ch,0)
            if self.output[node]:
                hits.update(self.output[node])
        return hits


class Engine:
    def __init__(self,rules,exceptions=()):
        self.rules = {}
        self.words,self.sounds,self.allowed = Trie(),Trie(),Trie()
        self.exact,self.patterns,self.groups = {},{},{}
        self.exceptions = list(exceptions)
        for i,row in enumerate(self.exceptions):
            self.allowed.add(row["term"],i)
        for row in rules:
            r = row.names if hasattr(row,"names") else row
            key,term,kind = r["id"],normalize(r["term"]),r["kind"]
            self.rules[key] = r
            if kind=="exact":
                self.exact.setdefault(term,[]).append(key)
            elif kind=="pattern":
                self.patterns[key] = PATTERNS[term]
            elif kind=="combo":
                parts = {compact(x) for x in term.split("+")}
                self.groups[key] = parts
                for part in parts:
                    self.words.add(part,(key,part))
            elif kind=="sound":
                self.sounds.add(phonetic(compact(term)),key)
            else:
                self.words.add(compact(term),key)
        for trie in (self.words,self.sounds,self.allowed):
            trie.compile()

    def match(self,scope,value):
        raw = normalize(value)
        # Only mask the allowed span. Other terms in the same submission still count.
        permitted = [self.exceptions[i] for i in self.allowed.find(raw)
                     if self.exceptions[i]["scope"] in ("all",scope)]
        for item in sorted(permitted,key=lambda x:-len(x["term"])):
            if item["domain"]:
                raw = URL.sub(lambda m:" " if m[1]==item["term"] else m[0],raw)
            else:
                raw = raw.replace(item["term"]," ")
        text = compact(raw)
        found = self.words.find(text)
        collapsed = REPEATS.sub(r"\1",text)
        if collapsed!=text:
            found |= self.words.find(collapsed)
        hits = set(self.exact.get(raw.strip(),()))
        for result in found:
            if isinstance(result,tuple):
                key = result[0]
                if all((key,p) in found for p in self.groups[key]):
                    hits.add(key)
            else:
                hits.add(result)
        if len(self.sounds.edges)>1:
            hits.update(self.sounds.find(phonetic(text)))
        for key,pattern in self.patterns.items():
            if pattern.search(raw):
                hits.add(key)
        # A code example can require review but never authorize adjacent prose.
        code = scope=="article" and ("~~~" in raw or chr(96)*3 in raw)
        result = []
        for key in hits:
            r = self.rules[key]
            if r["scope"] not in ("all",scope):
                continue
            if code and r["kind"]=="pattern" and r["term"] in ("外链","重复字符"):
                import markdown_it
                prose = " ".join(t.content for t in markdown_it.MarkdownIt().parse(raw)
                                 if t.type not in ("fence","code_block"))
                if not PATTERNS[r["term"]].search(prose):
                    continue
            if r["kind"]=="sound":
                r = dict(r,level=min(2,r["level"]))
            result.append(r)
        return sorted(result,key=lambda r:(-r["level"],r["id"]))
