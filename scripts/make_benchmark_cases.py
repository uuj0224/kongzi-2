"""Freeze a transparent, source-authored diagnostic set before any model runs.

Not an independently human-labelled test set: 50 topics, 2 correlated queries each.
Relevant IDs include all passages in the designated book containing the anchor.
Other passages may also be valid; report target-passage recovery, not full relevance.
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.retrieval import normalize

# book | evidence anchor | explicit query | paraphrase query
CASES = """论语|学而时习之|学而时习之是什么意思？|夫子，学过的知识为什么还要经常复习和实践？
论语|吾日三省吾身|曾子的吾日三省吾身反省什么？|每天检查自己替人办事是否尽心、与朋友交往是否守信，有何经典依据？
论语|巧言令色|巧言令色鲜矣仁如何理解？|一个人很会说好听的话、总是讨好别人，就说明他有仁德吗？
论语|和为贵|礼之用和为贵是什么意思？|与人相处只追求一团和气而不要原则，可以吗？
论语|敏于事而慎于言|敏于事而慎于言如何理解？|好学的人应该勤于行动、谨慎发言，并向有德者请教吗？
论语|不患人之不己知|不患人之不己知患不知人也是什么意思？|夫子，别人总不理解我，我是不是应该先学习理解别人？
论语|为政以德|为政以德譬如北辰是什么比喻？|用自身道德感召民众的治理方式，为什么被比作北极星？
论语|有耻且格|道之以德齐之以礼有何作用？|惩罚让人逃避处罚，道德和礼能否培养内心的羞耻与自觉？
论语|三十而立|三十而立四十而不惑出自哪里？|夫子，您从十五岁求学到七十岁的修养经历是怎样的？
论语|不敬，何以别乎|不敬何以别乎如何理解？|只给父母提供吃穿，没有尊敬，算真正的孝顺吗？
论语|色难|子夏问孝时孔子为什么说色难？|照顾父母时我总是不耐烦，除了做事还应该注意怎样的态度？
论语|温故而知新|温故而知新可以为师矣是什么意思？|复习旧知识同时产生新的理解，为何是成为老师的重要条件？
论语|君子不器|君子不器是什么意思？|君子的才能和修养为什么不应局限在一种用途之内？
论语|先行其言|先行其言而后从之如何理解？|我很会做承诺却不行动，夫子如何看待先做再说？
论语|学而不思则罔|学而不思则罔思而不学则殆是什么意思？|夫子，弟子只会埋头读书不反思，或只空想不学习，应该如何调整？
论语|不知为不知|知之为知之不知为不知是什么态度？|在别人面前承认自己不会，会不会显得很笨？
论语|人而无信|人而无信不知其可也是什么意思？|为什么诚信对一个人的立身如此重要，就像车子不能缺关键部件？
论语|见义不为|见义不为无勇也如何理解？|看见应当帮助的正义之事却没有行动，算不算缺少勇气？
论语|人而不仁|人而不仁如礼何如乐何是什么意思？|如果没有仁爱之心，再认真执行仪式和礼乐有意义吗？
论语|礼，与其奢也|礼与其奢也宁俭如何理解？|办礼仪和丧事时，奢华排场与节俭真情哪一个更重要？
论语|君子无所争|君子无所争必也射乎是什么意思？|在比赛中怎样既努力竞争又尊重对手、保持礼让？
论语|每事问|孔子入太庙每事问是不是不懂礼？|遇到不熟悉的仪式主动请教，会不会反而是尊重礼节？
论语|朝闻道|朝闻道夕死可矣是什么意思？|夫子，为什么领悟人生的道理被看得比生命长短还重要？
论语|放于利而行|放于利而行多怨如何理解？|如果做事只想着自己的利益，为什么容易招来别人的怨恨？
论语|见贤思齐|见贤思齐焉见不贤而内自省也是什么意思？|看到优秀的人和品行不好的人，我分别应该如何反省和学习？
论语|三人行|三人行必有我师焉是什么意思？|身边普通人的优点和缺点，都能成为我学习的机会吗？
论语|己所不欲|己所不欲勿施于人是什么意思？|自己不愿承受的事情，可以强加到别人身上吗？
论语|和而不同|君子和而不同小人同而不和如何理解？|夫子，我和朋友看法不同，怎样保持关系又不盲目附和？
论语|有教无类|有教无类是什么意思？|教育机会应该受到出身和身份的限制吗？
论语|不愤不启|不愤不启不悱不发是什么教学方法？|老师什么时候应该启发学生，而不是直接把答案全部告诉他？
史记|孔子生鲁昌平乡陬邑|《史记》记载孔子出生在哪里，字是什么？|请根据《史记》介绍孔子的出生地、姓名和表字。
史记|適周问礼|《史记》中孔子到周问礼见了谁？|《史记》记载哪位长者在孔子离周时赠送了劝诫的话？
史记|三月不知肉味|《史记》记载孔子闻韶后为何三月不知肉味？|在《史记》中，孔子到齐国学习哪种音乐，投入到忘记肉味？
史记|拘焉五日|《史记》中孔子为什么被匡人拘留五日？|根据《史记》，匡人将孔子误认成谁，造成了什么遭遇？
史记|孔子讲诵弦歌不衰|《史记》如何记载孔子陈蔡绝粮时的表现？|《史记》中孔子被围、学生病倒后，他有没有停止讲学和音乐？
史记|孔子年七十三|《史记》记载孔子去世时多少岁？|请依据《史记》回答孔子逝世的年龄和鲁国君主纪年。
史记|颜回者，鲁人也|《史记》中颜回是哪里人，字什么？|依据《史记》，颜回的籍贯、表字及与老师的年龄差是多少？
史记|子夏居西河教授|《史记》记载子夏在孔子去世后在哪里教学？|《史记》中哪位弟子居西河教授，成为魏文侯的老师？
史记|以貌取人，失之子羽|《史记》中以貌取人失之子羽说明什么？|依据《史记》，孔子用宰予和子羽的例子反省过哪些识人错误？
史记|子贡一出，存鲁|《史记》怎样概括子贡出使对五国的影响？|根据《史记》，子贡外交活动对鲁、齐、吴、晋、越分别产生何种结果？
礼记|教学相长|《礼记》中的教学相长是什么意思？|《礼记》为什么说学习让人发现不足，教别人让人发现困惑？
礼记|独学而无友|《礼记》如何评价独学而无友？|按《礼记》的说法，一个人学习又没有朋友交流会带来什么问题？
礼记|善问者如攻坚木|《礼记》善问者如攻坚木是什么意思？|《礼记》认为提出问题时，应该先从容易的部分入手还是先攻难点？
礼记|大道之行也，天下为公|《礼记》如何描述天下为公的大同社会？|《礼记》描绘的理想社会怎样照顾老人、儿童和孤弱者？
礼记|礼之初，始诸饮食|《礼记》认为礼的最初起源是什么？|根据《礼记》，早期礼仪与吃饭饮食之间有什么关系？
礼记|喜、怒、哀、惧、爱、恶、欲|《礼记》记载的七情包括哪些？|《礼记》把哪些不需要学习就会产生的感受归为人的七种情感？
礼记|麟凤龟龙谓之四灵|《礼记》中的四灵指什么？|依据《礼记》，被合称为四种灵物的是哪四类动物？
礼记|天无私覆|《礼记》三无私分别是什么？|《礼记》如何用天空、大地和日月的公平无私说明待人原则？
礼记|不宝金玉，而忠信以为宝|《礼记》儒行中儒者以什么为宝？|《礼记》中的儒者为何把忠诚信实看得比金银珠玉更珍贵？
礼记|闻流言不信|《礼记》儒行怎样描述朋友之间对待流言的态度？|按《礼记》的交友原则，好友久未相见时应该轻信关于对方的传言吗？"""


def build():
    raw = (ROOT / 'data/passages.json').read_bytes()
    passages = json.loads(raw)
    items = []
    for topic, line in enumerate(CASES.splitlines(), 1):
        book, anchor, explicit, paraphrase = line.split('|')
        relevant = [p for p in passages if p['book'] == book and normalize(anchor) in normalize(p['text'])]
        if not relevant:
            raise ValueError(f'Anchor missing: {book} {anchor}')
        for category, question in [('explicit', explicit), ('paraphrase', paraphrase)]:
            items.append(dict(id=f'q{topic:02}-{category}', topic=topic, category=category,
                              book=book, question=question, relevant_ids=[p['id'] for p in relevant],
                              anchor=anchor, evidence=[dict(id=p['id'], text=p['text']) for p in relevant]))
    dataset = dict(version='source-authored-v1', annotation='AI source-authored diagnostic qrels; not independently human-reviewed or exhaustive relevance labels',
                   caveats=['50 paired topics; 100 queries are not independent', 'Written after reading the corpus, before retrieval outcomes',
                            'Existing notes are indexed; source overlap can inflate scores', 'No out-of-domain rejection or answer-quality measurement'],
                   corpus_sha256=hashlib.sha256(raw).hexdigest(), items=items)
    path = ROOT / 'data/retrieval_eval.json'
    path.write_text(json.dumps(dataset, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(dict(queries=len(items), topics=topic, dataset_sha256=hashlib.sha256(path.read_bytes()).hexdigest()), ensure_ascii=False))


if __name__ == '__main__':
    build()
