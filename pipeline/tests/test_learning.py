import json

from qtnews.learning import AUTO_ACTIVATE_AT, learn_from_edits, learned_guide


class FakeLLM:
    """Отвечает по очереди заготовленными JSON"""
    def __init__(self, answers):
        self.answers = list(answers)

    def complete(self, **kw):
        return json.dumps(self.answers.pop(0), ensure_ascii=False)


class FakeCMS:
    def __init__(self, edits, rules=None):
        self.edits = edits
        self.rules = rules or []
        self.updated_edits = {}
        self.style = {}
        self.recent = []

    def ai_style(self):
        return self.style

    def update_ai_style(self, data):
        self.style.update(data)

    def recent_analyzed_edits(self, limit=8):
        return self.recent[:limit]

    def unanalyzed_edits(self, before, limit=5):
        return self.edits[:limit]

    def update_edit(self, i, data):
        self.updated_edits[i] = data

    def ai_rules(self):
        return self.rules

    def create_ai_rule(self, data):
        doc = {"id": len(self.rules) + 100, **data}
        self.rules.append(doc)
        return doc

    def update_ai_rule(self, i, data):
        next(r for r in self.rules if r["id"] == i).update(data)


ANALYSIS = {"types": ["заголовок"], "summary": "Сократил заголовок", "changes": [{"what": "убрал источник", "why": "длинно"}],
            "rules": [{"rule": "Не начинай заголовок с названия издания", "category": "заголовок",
                       "before": "9to5Mac: Apple…", "after": "Apple…"}]}


def test_new_rule_then_confirmed_and_activated():
    cms = FakeCMS([{"id": 1, "article": 10, "titleBefore": "a", "titleAfter": "b", "stats": {}}])
    stats = learn_from_edits(cms, FakeLLM([ANALYSIS]), "m")
    assert stats["analyzed"] == 1 and stats["rules_new"] == 1
    rule = cms.rules[0]
    assert rule["active"] is False and rule["editIds"] == ["10"]
    assert cms.updated_edits[1]["analysis"]["summary"] == "Сократил заголовок"

    # правка другой статьи с тем же правилом → подтверждение и автовключение
    cms.edits = [{"id": 2, "article": 11, "stats": {}}]
    merge = {"items": [{"candidate": 0, "match": rule["id"], "text": "Не начинай заголовок с названия издания-источника"}]}
    stats = learn_from_edits(cms, FakeLLM([ANALYSIS, merge]), "m")
    assert stats["rules_confirmed"] == 1 and stats["activated"] == 1
    assert rule["evidence"] == AUTO_ACTIVATE_AT and rule["active"] is True
    assert "издания-источника" in rule["rule"]
    guide = learned_guide(cms)
    assert "издания-источника" in guide and "было:" in guide


def test_same_article_not_counted_and_locked_rule_untouched():
    rule = {"id": 5, "rule": "Своё правило", "evidence": 1, "active": False, "locked": True, "editIds": ["10"]}
    cms = FakeCMS([{"id": 3, "article": 10, "stats": {}}], [rule])
    merge = {"items": [{"candidate": 0, "match": 5, "text": "Другое"}]}
    learn_from_edits(cms, FakeLLM([ANALYSIS, merge]), "m")
    assert rule["evidence"] == 1 and rule["rule"] == "Своё правило"  # та же статья — не подтверждение
    cms.edits = [{"id": 4, "article": 12, "stats": {}}]
    learn_from_edits(cms, FakeLLM([ANALYSIS, merge]), "m")
    assert rule["evidence"] == 2 and rule["rule"] == "Своё правило" and rule["active"] is False  # закреплено


def test_lexicon_profile_and_guide():
    from qtnews.learning import PROFILE_EVERY
    diff = [["=", "Компания "], ["-", "жүзеге асырды"], ["+", "жасады"], ["=", " жаңарту."]]
    edits = [{"id": i, "article": 20 + i, "stats": {"changeRatio": 0.3}, "diff": diff,
              "titleAfter": "Т", "excerptAfter": "А", "textAfter": "Редактор мәтіні " * 20} for i in range(PROFILE_EVERY)]
    cms = FakeCMS(list(edits))
    cms.recent = [dict(e, analysis={"summary": "s", "structure": "лид қысқарды"}) for e in edits]
    analysis = dict(ANALYSIS, rules=[], wording=[{"ai": "жүзеге асырды", "human": "жасады", "why": "канцелярит"}])
    profile = {"profile": "1. Структура: лид — одно предложение. " * 10}
    stats = learn_from_edits(cms, FakeLLM([analysis] * PROFILE_EVERY + [profile]), "m", limit=10)
    assert stats["analyzed"] == PROFILE_EVERY and stats["style"]["profile_updated"]
    # одна правка — один голос за пару (diff и аналитик нашли одно и то же)
    assert cms.style["lexicon"]["жүзеге асырды"]["жасады"] == PROFILE_EVERY
    assert cms.style["editsSinceProfile"] == 0 and "Редактор мәтіні" in cms.style["exemplar"]
    guide = learned_guide(cms)
    assert "Портрет стиля" in guide and "жүзеге асырды → жасады" in guide and "<example>" in guide
    cms.style["useInWriter"] = False
    assert learned_guide(cms) == ""
