#!/usr/bin/env python3
"""节气诗词卡：每日生成一张节气卡（节气日）或倒计时卡（普通日子）。

节气日期用太阳视黄经近似算法（Meeus 低精度公式，误差约数分钟）逐年求解，
太阳到达各节气黄经（每 15°）的时刻即交节时刻，按北京时间（UTC+8）定日期。
传统节日（春节/元宵/端午/七夕/中秋/重阳）用农历节日公历日期查表（2026–2030），
清明、冬至本身即节气。
"""
import math
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

CST = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parent
CARDS = ROOT / "cards"
W, H = 800, 1000

# ---------------- 节气天文计算 ----------------

def sun_longitude(dt: datetime) -> float:
    """太阳视黄经（度），Meeus 低精度公式。"""
    jd = dt.timestamp() / 86400.0 + 2440587.5
    n = jd - 2451545.0
    mean_lon = (280.460 + 0.9856474 * n) % 360.0
    anomaly = math.radians((357.528 + 0.9856003 * n) % 360.0)
    lam = mean_lon + 1.915 * math.sin(anomaly) + 0.020 * math.sin(2 * anomaly)
    return lam % 360.0


def _signed_diff(lon: float, target: float) -> float:
    return (lon - target + 540.0) % 360.0 - 180.0


def term_moment(year: int, target: float) -> datetime:
    """求某年太阳黄经到达 target 的时刻（UTC）。"""
    start = datetime(year, 1, 1, tzinfo=timezone.utc) - timedelta(hours=12)
    step = timedelta(hours=12)
    prev_t = start
    prev_d = _signed_diff(sun_longitude(start), target)
    for i in range(1, 800):
        t = start + step * i
        d = _signed_diff(sun_longitude(t), target)
        if prev_d < 0 <= d and (d - prev_d) < 5:  # 正常穿越（非回绕跳变）
            lo, hi = prev_t, t
            for _ in range(50):
                mid = lo + (hi - lo) / 2
                if _signed_diff(sun_longitude(mid), target) < 0:
                    lo = mid
                else:
                    hi = mid
            return hi
        prev_t, prev_d = t, d
    raise RuntimeError(f"未找到 {year} 年黄经 {target} 的交节时刻")


# ---------------- 节气文案 ----------------
# 每项：名称, 黄经, 季节, 三候[(候名, 简述)], 诗词, 出处, 应景句

TERMS = [
    ("小寒", 285, "冬", [("雁北乡", "大雁开始向北迁徙"), ("鹊始巢", "喜鹊开始筑巢"), ("雉始雊", "野鸡感阳而鸣")],
     "小寒连大吕，欢鹊垒新巢", "唐 · 元稹《咏廿四气诗·小寒十二月节》", "岁暮天寒，宜围炉，宜静候新春。"),
    ("大寒", 300, "冬", [("鸡乳", "母鸡开始孵小鸡"), ("征鸟厉疾", "鹰隼盘旋捕食更疾"), ("水泽腹坚", "水域冰层冻到最厚")],
     "旧雪未及消，新雪又拥户", "宋 · 邵雍《大寒吟》", "一年中最冷的时节，藏好暖意，等春来。"),
    ("立春", 315, "春", [("东风解冻", "东风送暖，冰雪消融"), ("蛰虫始振", "冬眠的虫子苏醒活动"), ("鱼陟负冰", "鱼游近水面，背负薄冰")],
     "律回岁晚冰霜少，春到人间草木知", "宋 · 张栻《立春偶成》", "东风送暖，万物复苏，一年的好光景从这里开始。"),
    ("雨水", 330, "春", [("獭祭鱼", "水獭捕鱼陈列水边"), ("鸿雁来", "大雁自南归来"), ("草木萌动", "草木抽芽，春意萌发")],
     "好雨知时节，当春乃发生", "唐 · 杜甫《春夜喜雨》", "雨润万物，草木萌动，春意渐浓。"),
    ("惊蛰", 345, "春", [("桃始华", "桃花开始绽放"), ("仓庚鸣", "黄鹂鸟鸣叫"), ("鹰化为鸠", "鹰隐匿，布谷鸟渐多")],
     "微雨众卉新，一雷惊蛰始", "唐 · 韦应物《观田家》", "春雷乍动，蛰虫惊醒，桃花初绽。"),
    ("春分", 0, "春", [("玄鸟至", "燕子飞回北方"), ("雷乃发声", "春雷开始响起"), ("始电", "闪电开始出现")],
     "春分雨脚落声微，柳岸斜风带客归", "宋 · 徐铉《七绝·苏醒》", "昼夜平分，燕子归来，春光正好。"),
    ("清明", 15, "春", [("桐始华", "桐花开始开放"), ("田鼠化为鴽", "田鼠隐匿，鹌鹑类小鸟渐多"), ("虹始见", "雨后彩虹开始出现")],
     "清明时节雨纷纷，路上行人欲断魂", "唐 · 杜牧《清明》", "气清景明，宜踏青，宜追思。"),
    ("谷雨", 30, "春", [("萍始生", "浮萍开始生长"), ("鸣鸠拂其羽", "布谷鸟抖羽鸣叫催耕"), ("戴胜降于桑", "戴胜鸟落在桑树上")],
     "谷雨春光晓，山川黛色青", "唐 · 元稹《咏廿四气诗·谷雨三月中》", "雨生百谷，春将尽，夏将至。"),
    ("立夏", 45, "夏", [("蝼蝈鸣", "蝼蛄在田间鸣叫"), ("蚯蚓出", "蚯蚓爬出地面"), ("王瓜生", "王瓜藤蔓快速生长")],
     "绿树阴浓夏日长，楼台倒影入池塘", "宋 · 高骈《山亭夏日》", "夏日初临，绿树成荫，万物并秀。"),
    ("小满", 60, "夏", [("苦菜秀", "苦菜枝叶繁茂"), ("靡草死", "喜阴的细草枯死"), ("麦秋至", "麦子将熟，迎来麦收时节")],
     "小满天逐热，温风沐麦圆", "唐 · 元稹《咏廿四气诗·小满四月中》", "麦粒渐满，将熟未熟，恰是小满好时节。"),
    ("芒种", 75, "夏", [("螳螂生", "螳螂破卵而出"), ("鵙始鸣", "伯劳鸟开始鸣叫"), ("反舌无声", "反舌鸟停止鸣叫")],
     "时雨及芒种，四野皆插秧", "宋 · 陆游《时雨》", "有芒之谷可种，忙种忙收，不负时光。"),
    ("夏至", 90, "夏", [("鹿角解", "雄鹿的角开始脱落"), ("蜩始鸣", "蝉开始鸣叫"), ("半夏生", "喜阴的半夏药草生长")],
     "昼晷已云极，宵漏自此长", "唐 · 韦应物《夏至避暑北池》", "白昼最长，阳气最盛，宜纳凉，宜静心。"),
    ("小暑", 105, "夏", [("温风至", "热风开始吹拂"), ("蟋蟀居壁", "蟋蟀躲到墙角避暑"), ("鹰始鸷", "幼鹰开始学飞搏击")],
     "倏忽温风至，因循小暑来", "唐 · 元稹《咏廿四气诗·小暑六月节》", "暑气渐盛，温风拂面，夏意正浓。"),
    ("大暑", 120, "夏", [("腐草为萤", "萤火虫在草丛飞舞"), ("土润溽暑", "土地潮湿闷热"), ("大雨时行", "常有大雨降临")],
     "赤日几时过，清风无处寻", "宋 · 曾几《大暑》", "一年中最热的时候，宜躲暑，宜听雨。"),
    ("立秋", 135, "秋", [("凉风至", "凉风开始吹来"), ("白露生", "清晨出现露水"), ("寒蝉鸣", "寒蝉鸣叫")],
     "乳鸦啼散玉屏空，一枕新凉一扇风", "宋 · 刘翰《立秋》", "秋意初起，凉风有信，暑气渐消。"),
    ("处暑", 150, "秋", [("鹰乃祭鸟", "老鹰捕鸟陈列如祭"), ("天地始肃", "万物开始凋零肃杀"), ("禾乃登", "稻谷成熟收获")],
     "处暑无三日，新凉直万金", "宋 · 苏泂《长江二首》", "暑气至此而止，新凉渐生，五谷将登。"),
    ("白露", 165, "秋", [("鸿雁来", "大雁南飞避寒"), ("玄鸟归", "燕子飞回南方"), ("群鸟养羞", "鸟类储存食物过冬")],
     "蒹葭苍苍，白露为霜", "《诗经 · 秦风 · 蒹葭》", "露凝而白，秋意渐深，宜添衣，宜望远。"),
    ("秋分", 180, "秋", [("雷始收声", "雷声渐渐收歇"), ("蛰虫坯户", "虫子封洞准备冬眠"), ("水始涸", "河湖水位开始下降")],
     "秋分客尚在，竹露夕微微", "唐 · 杜甫《晚晴》", "昼夜再次平分，秋高气爽，蟹肥菊黄。"),
    ("寒露", 195, "秋", [("鸿雁来宾", "最后一批大雁南迁"), ("雀入大水为蛤", "雀鸟隐匿，蛤蜊渐多"), ("菊有黄华", "菊花普遍盛开")],
     "寒露惊秋晚，朝看菊渐黄", "唐 · 元稹《咏廿四气诗·寒露九月节》", "露寒而冷，菊花盛开，深秋已至。"),
    ("霜降", 210, "秋", [("豺乃祭兽", "豺狼捕猎陈列如祭"), ("草木黄落", "草木枯黄落叶"), ("蛰虫咸俯", "虫子全部俯伏冬眠")],
     "霜降三旬后，蓂余一叶秋", "唐 · 元稹《咏廿四气诗·霜降九月中》", "天气渐寒，初霜始降，草木黄落。"),
    ("立冬", 225, "冬", [("水始冰", "水面开始结冰"), ("地始冻", "土地开始冻结"), ("雉入大水为蜃", "野鸡隐匿，大蛤渐多")],
     "冻笔新诗懒写，寒炉美酒时温", "唐 · 李白《立冬》", "冬日初临，水始冰，地始冻，宜进补，宜藏暖。"),
    ("小雪", 240, "冬", [("虹藏不见", "彩虹不再出现"), ("天气上升地气下降", "阴阳不交，天地闭塞"), ("闭塞而成冬", "万物闭藏，冬意已成")],
     "小雪已晴芦叶暗，长波乍急鹤声嘶", "宋 · 陈与义《小雪》", "小雪初降，天地闭塞，冬意渐浓。"),
    ("大雪", 255, "冬", [("鹖鴠不鸣", "寒号鸟不再鸣叫"), ("虎始交", "老虎开始求偶"), ("荔挺出", "兰草类植物抽芽")],
     "千山鸟飞绝，万径人踪灭", "唐 · 柳宗元《江雪》", "雪盛之时，千山披素，宜围炉，宜观雪。"),
    ("冬至", 270, "冬", [("蚯蚓结", "蚯蚓蜷曲冬眠"), ("麋角解", "麋鹿的角开始脱落"), ("水泉动", "地下水泉开始流动")],
     "天时人事日相催，冬至阳生春又来", "唐 · 杜甫《小至》", "夜最长，昼最短，冬至一阳生，春归有期。"),
]

TERM_BY_NAME = {t[0]: t for t in TERMS}

# 传统节日（农历节日对应的公历日期，查表 2026–2030）
FESTIVALS = {
    "春节": (["2026-02-17", "2027-02-06", "2028-01-26", "2029-02-13", "2030-02-03"],
             "爆竹声中一岁除，春风送暖入屠苏", "宋 · 王安石《元日》", "辞旧迎新，阖家团圆，新的一年从今天开始。"),
    "元宵节": (["2026-03-03", "2027-02-20", "2028-02-09", "2029-02-27", "2030-02-17"],
               "月上柳梢头，人约黄昏后", "宋 · 欧阳修《生查子·元夕》", "灯火良宵，团圆美满。"),
    "端午节": (["2026-06-19", "2027-06-09", "2028-05-28", "2029-06-16", "2030-06-05"],
               "节分端午自谁言，万古传闻为屈原", "唐 · 文秀《端午》", "佩香囊，食粽子，纪念屈原。"),
    "七夕节": (["2026-08-19", "2027-08-08", "2028-07-28", "2029-08-16", "2030-08-05"],
               "天阶夜色凉如水，卧看牵牛织女星", "唐 · 杜牧《秋夕》", "鹊桥相会，有情人终成眷属。"),
    "中秋节": (["2026-09-25", "2027-09-15", "2028-10-03", "2029-09-22", "2030-09-12"],
               "但愿人长久，千里共婵娟", "宋 · 苏轼《水调歌头》", "月圆人团圆，千里共此时。"),
    "重阳节": (["2026-10-18", "2027-10-08", "2028-10-26", "2029-10-16", "2030-10-05"],
               "遥知兄弟登高处，遍插茱萸少一人", "唐 · 王维《九月九日忆山东兄弟》", "登高望远，敬老祈福。"),
}
FESTIVAL_BY_DATE = {}
for _name, (_dates, _poem, _src, _line) in FESTIVALS.items():
    for _d in _dates:
        FESTIVAL_BY_DATE[_d] = (_name, _poem, _src, _line)

SEASON_STYLE = {
    "春": ((238, 246, 236), (74, 124, 89), (38, 64, 46)),
    "夏": ((232, 244, 244), (42, 127, 127), (28, 66, 66)),
    "秋": ((251, 243, 226), (176, 125, 43), (84, 60, 20)),
    "冬": ((237, 241, 245), (91, 113, 134), (46, 58, 72)),
}
WEEKDAYS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]


def term_dates(year: int):
    """返回 [(名称, 交节时刻CST, 日期)]，按时间排序。"""
    out = []
    for name, lon, *_ in TERMS:
        moment = term_moment(year, float(lon)).astimezone(CST)
        if moment.year == year:
            out.append((name, moment, moment.date()))
    return sorted(out, key=lambda x: x[1])


# ---------------- 绘图 ----------------

FONT_CANDIDATES = {
    "serif_bold": ["/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
                   "/usr/share/fonts/truetype/noto/NotoSerifCJK-Bold.ttc"],
    "serif": ["/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
              "/usr/share/fonts/truetype/noto/NotoSerifCJK-Regular.ttc"],
    "sans": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
             "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"],
    "sans_bold": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
                  "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"],
}


def load_font(kind: str, size: int):
    for path in FONT_CANDIDATES[kind]:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def wrap(draw, text, font, max_width):
    lines, cur = [], ""
    for ch in text:
        if draw.textlength(cur + ch, font=font) <= max_width:
            cur += ch
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    if len(lines) > 1 and len(lines[-1]) == 1 and lines[-1] in "。，；、！？":
        lines[-2] += lines[-1]
        lines.pop()
    return lines


def center_text(draw, y, text, font, fill):
    w = draw.textlength(text, font=font)
    draw.text(((W - w) / 2, y), text, font=font, fill=fill)
    return y + font.size


def draw_card(today: date, kind: str, main_term: str, moment: datetime,
              days: int, current_term: str, festival=None, festival_only=False) -> Path:
    name, lon, season, pentads, poem, poem_src, line = TERM_BY_NAME[main_term]
    if festival:
        _, poem, poem_src, line = festival
    if festival_only:
        pentads = TERM_BY_NAME[current_term][3]
        season = TERM_BY_NAME[current_term][2]
    bg, accent, dark = SEASON_STYLE[season]
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 16], fill=accent)
    d.rectangle([0, H - 16, W, H], fill=accent)

    f_small = load_font("sans", 26)
    f_date = load_font("sans", 30)
    center_text(d, 52, "节 气 诗 词 卡", f_small, accent)
    center_text(d, 92, f"{today.year}年{today.month}月{today.day}日 · {WEEKDAYS[today.weekday()]}", f_date, dark)

    y = 170
    if kind == "term":
        title = festival[0] if festival else name
        y = center_text(d, y, title, load_font("serif_bold", 150), dark) + 26
        if festival_only:
            sub = f"今处{current_term}节气 · 下一节气{name}在 {days} 天后"
        elif festival:
            sub = f"{name} · 太阳黄经 {lon}° · 交节 {moment.month}月{moment.day}日 {moment:%H:%M}"
        else:
            sub = f"太阳黄经 {lon}° · 今日 {moment:%H:%M} 交节"
        y = center_text(d, y, sub, f_date, accent) + 44
        f_p = load_font("sans", 30)
        for i, (pname, pdesc) in enumerate(pentads):
            y = center_text(d, y, f"{'一二三'[i]}候 · {pname}：{pdesc}", f_p, dark) + 16
        y += 22
    else:
        title = f"距{name}"
        y = center_text(d, y, title, load_font("serif_bold", 76), dark) + 10
        num = str(days)
        f_num = load_font("serif_bold", 230)
        f_tian = load_font("serif_bold", 64)
        total_w = d.textlength(num, font=f_num) + 18 + d.textlength("天", font=f_tian)
        x = (W - total_w) / 2
        d.text((x, y), num, font=f_num, fill=accent)
        d.text((x + d.textlength(num, font=f_num) + 18, y + 150), "天", font=f_tian, fill=dark)
        y += 280
        y = center_text(d, y, f"{name}交节：{moment.month}月{moment.day}日 {moment:%H:%M}（北京时间）", f_date, accent) + 22
        y = center_text(d, y, f"今处{current_term}节气 · {name}一候：{pentads[0][0]}", f_small, dark) + 40

    # 诗词框
    f_poem = load_font("serif", 36)
    f_src = load_font("sans", 24)
    poem_lines = wrap(d, poem, f_poem, W - 200)
    box_h = 56 + len(poem_lines) * 52 + 44
    d.rounded_rectangle([70, y, W - 70, y + box_h], radius=18, fill=(255, 255, 255), outline=accent, width=2)
    py = y + 30
    for ln in poem_lines:
        py = center_text(d, py, ln, f_poem, dark) + 12
    center_text(d, py + 4, poem_src, f_src, accent)
    y += box_h + 44

    f_line = load_font("serif", 32)
    for ln in wrap(d, line, f_line, W - 180):
        y = center_text(d, y, ln, f_line, dark) + 14

    center_text(d, H - 78, "MiuWaiban · 造物工坊 · 节气诗词卡", f_small, accent)
    CARDS.mkdir(parents=True, exist_ok=True)
    path = CARDS / f"{today.isoformat()}.png"
    img.save(path)
    return path


# ---------------- README ----------------

def update_readme(today: date, today_block: str):
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8") if readme.exists() else ""
    cards = sorted(CARDS.glob("*.png"), reverse=True)
    archive_lines = [f"- [{c.stem}](cards/{c.name})" for c in cards]
    archive = "\n".join(archive_lines) if archive_lines else "（暂无）"
    if "<!-- TODAY:START -->" in text and "<!-- ARCHIVE:START -->" in text:
        head, rest = text.split("<!-- TODAY:START -->", 1)
        _, rest = rest.split("<!-- TODAY:END -->", 1)
        mid, tail = rest.split("<!-- ARCHIVE:START -->", 1)
        _, tail = tail.split("<!-- ARCHIVE:END -->", 1)
        text = (head + "<!-- TODAY:START -->\n" + today_block + "\n<!-- TODAY:END -->" + mid +
                "<!-- ARCHIVE:START -->\n" + archive + "\n<!-- ARCHIVE:END -->" + tail)
    else:
        text = ("# 节气诗词卡\n\n每天 06:57（北京时间）更新一张节气卡：节气日是节气卡（物候三候+诗词），"
                "普通日子是距下一节气的倒计时卡。节气日期由太阳黄经天文算法逐年计算，"
                "传统节日日期查表（2026–2030）。\n\n## 今日卡\n\n<!-- TODAY:START -->\n" + today_block +
                "\n<!-- TODAY:END -->\n\n## 归档\n\n<!-- ARCHIVE:START -->\n" + archive +
                "\n<!-- ARCHIVE:END -->\n")
    readme.write_text(text, encoding="utf-8")


def main():
    today = datetime.now(CST).date()
    all_terms = term_dates(today.year - 1) + term_dates(today.year) + term_dates(today.year + 1)
    all_terms.sort(key=lambda x: x[1])
    print(f"今日 {today}（北京时间）")
    for name, moment, d in term_dates(today.year):
        print(f"  {today.year} {name}: {d} {moment:%H:%M}")

    festival = FESTIVAL_BY_DATE.get(today.isoformat())
    todays_term = next((t for t in all_terms if t[2] == today), None)
    current = max((t for t in all_terms if t[2] <= today), key=lambda x: x[1])
    nxt = min((t for t in all_terms if t[2] > today), key=lambda x: x[1])

    if todays_term:
        name, moment, _ = todays_term
        path = draw_card(today, "term", name, moment, 0, current[0], festival)
        title = festival[0] if festival else name
        summary = f"今日{title}，{moment:%H:%M} 交节。"
        poem = festival[1] if festival else TERM_BY_NAME[name][4]
        poem_src = festival[2] if festival else TERM_BY_NAME[name][5]
    elif festival:
        # 节日卡：以节日诗词为主，下一节气信息附后
        name, moment, _ = nxt
        days = (moment.date() - today).days
        path = draw_card(today, "term", name, moment, days, current[0], festival, festival_only=True)
        summary = f"今日{festival[0]}；下一节气{name}在 {days} 天后（{moment.date()}）。"
        poem, poem_src = festival[1], festival[2]
    else:
        name, moment, _ = nxt
        days = (moment.date() - today).days
        path = draw_card(today, "countdown", name, moment, days, current[0])
        summary = f"距{name}还有 {days} 天（{moment.date()} {moment:%H:%M} 交节），今处{current[0]}节气。"
        poem, poem_src = TERM_BY_NAME[name][4], TERM_BY_NAME[name][5]

    today_block = (f"![今日卡](cards/{path.name})\n\n**{summary}**\n\n> {poem}\n>\n> ——{poem_src}\n\n"
                   f"下一节气：**{nxt[0]}**（{nxt[2]} {nxt[1]:%H:%M} 交节，北京时间）")
    update_readme(today, today_block)
    print("已生成", path, "|", summary)


if __name__ == "__main__":
    main()
