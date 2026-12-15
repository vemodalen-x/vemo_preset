"""Original teaching exercises. No reference pixels or photographer presets are stored."""

from dataclasses import dataclass
from math import hypot

DOCUMENTARY = "马格南纪实"
FASHION = "时尚摄影"


@dataclass(frozen=True)
class Lesson:
    group: str
    author: str
    work: str
    title: str
    observation: str
    shoot: tuple[str, str, str]
    question: str
    topic: str
    sequence: str
    # Each criterion is a measurable target (0–100), plus its relative importance.
    targets: dict[str, tuple[int, int]]
    tone: str
    params: dict


LESSONS = {
    "moment": Lesson(
        DOCUMENTARY,
        "亨利·卡蒂埃-布列松",
        "Henri Cartier-Bresson · Behind the Gare Saint-Lazare, Paris, 1932",
        "几何与瞬间",
        "先看栏杆、倒影和水面组成的结构，再看脚尖与水面之间的空隙。提前或延后一帧，画面关系会怎样变化？",
        (
            "找一道斜线或拱门，在通行区外固定机位。",
            "先拍空画面，再等人物走入。保留动作前、中、后的照片。",
            "把相邻三帧并排，检查手脚是否与背景粘连。",
        ),
        "哪个瞬间让人物轮廓和背景的线条刚好分开？",
        "同一场景，为什么偏偏留下这一帧？",
        "远空间 中入画 近线索 中交会 近余波 远空场",
        {"长线": (85, 3), "明暗跨度": (74, 3), "边缘干净": (76, 2), "留白": (40, 2)},
        "银盐街景",
        dict(Contrast2012=27, Highlights2012=-24, Shadows2012=9, Saturation=-100, GrainAmount=16),
    ),
    "layers": Lesson(
        DOCUMENTARY,
        "亚历克斯·韦伯",
        "Alex Webb · The Suffering of Light, 2011",
        "色彩与多层空间",
        "把画面分成近、中、远三个区域，沿不同色块移动视线。看前景遮挡是否仍给远处的人和事留下阅读入口。",
        (
            "在有阴影的街角找两个相互呼应的颜色。",
            "让近处物体进入边缘，同时为中景动作和远景线索留位置。",
            "向左右各挪半步，检查色块边缘和人物关系。",
        ),
        "遮住前景再放开，画面是否多了一层有意义的信息？",
        "一张街景里，视线可以走多远？",
        "远色场 近前景 中交错 远纵深 近回色 中落点",
        {"色相丰富": (85, 3), "分区纹理": (93, 3), "饱和度": (56, 2), "明暗跨度": (78, 2)},
        "街角浓彩",
        dict(Contrast2012=22, Highlights2012=-32, Shadows2012=-14, Saturation=8, Vibrance=22),
    ),
    "ordinary": Lesson(
        DOCUMENTARY,
        "马丁·帕尔",
        "Martin Parr · The Last Resort, 1986",
        "日常与反差",
        "看海滨度假场景里的招牌、食物和塑料物件。试着找出物品与行为之间的反差，保留具体环境。",
        (
            "选一个日常场所，先拍清楚公共空间的用途。",
            "记录两件意外并置的物品，比较正面光与侧光。",
            "检查照片和说明是否尊重被摄者，不拿人物窘境制造笑点。",
        ),
        "反差来自画面中真实存在的物件，还是只靠文案解释？",
        "习以为常的角落，有哪些意外的颜色组合？",
        "中日常 远场所 近物件 中并置 近反差 远回望",
        {"亮度": (66, 3), "饱和度": (63, 3), "色相丰富": (76, 2), "留白": (24, 2)},
        "日光直彩",
        dict(
            Exposure2012=0.23,
            Contrast2012=12,
            Highlights2012=-12,
            Shadows2012=22,
            Saturation=14,
            Vibrance=8,
        ),
    ),
    "context": Lesson(
        DOCUMENTARY,
        "苏珊·梅塞拉斯",
        "Susan Meiselas · Nicaragua, June 1978–July 1979, 1981",
        "现场与上下文",
        "看一组纪实照片怎样交代时间、环境和不同人物的立场。对照图注，区分亲眼所见、被摄者所说和自己的解释。",
        (
            "在获得同意后记录日常场景，用一张远景交代地点。",
            "补上人与环境的关系和能解释过程的细节。",
            "向当事人核实事实与公开范围，隐去不必要的身份信息。",
        ),
        "拿掉图注以后，哪种误读最可能发生？需要补哪张证据？",
        "除了主角，一组照片还要交代什么？",
        "远地点 中关系 近证据 中过程 远变化 近回声",
        {"分区纹理": (75, 3), "留白": (32, 2), "明暗跨度": (64, 2), "亮度": (50, 3)},
        "现场中性",
        dict(Contrast2012=4, Highlights2012=-26, Shadows2012=16, Saturation=-4, Vibrance=4),
    ),
    "motion": Lesson(
        FASHION,
        "理查德·阿维顿",
        "Richard Avedon · Dovima with Elephants, Paris, 1955",
        "动作与轮廓",
        "沿手臂和裙摆的方向读图，再看轻盈面料与周围大体量形状的反差。练习时用简单背景与道具即可。",
        (
            "与模特商定一段舒适的转身动作，先拍静止的全身。",
            "连续记录起步、展开和停下，给手脚与衣摆留出边界。",
            "检查四肢轮廓及衣料方向，选一帧动作到位的照片。",
        ),
        "手势和衣摆是否共同指向服装的设计重点？",
        "怎么让一件衣服在照片里动起来？",
        "中登场 远全身 中起势 近衣摆 远展开 中停顿",
        {"竖幅": (90, 3), "明暗跨度": (82, 3), "边缘干净": (88, 2), "留白": (53, 2)},
        "硬光轮廓",
        dict(Contrast2012=40, Highlights2012=-14, Shadows2012=-6, Saturation=-100, GrainAmount=4),
    ),
    "shape": Lesson(
        FASHION,
        "欧文·佩恩",
        "Irving Penn · Irving Penn Regards the Work of Issey Miyake, 1999",
        "造型与留白",
        "把衣服当作立体形状，观察剪裁如何改变身体的外轮廓。背景越简洁，边缘、折痕和空隙越重要。",
        (
            "用一面干净的墙和单侧柔光，保持相机高度一致。",
            "同一造型拍正面、侧面和背面，让衣料轮廓充分展开。",
            "补一张褶皱或接缝，再检查浅色面料是否保有纹理。",
        ),
        "缩成小图，哪张的服装形状最清楚，四周空隙也最稳定？",
        "背景越简单，衣服的线条越难拍吗？",
        "远造型 中正面 中侧面 近材质 近折线 远剪影",
        {"居中": (98, 3), "边缘干净": (94, 3), "留白": (70, 3), "竖幅": (85, 1)},
        "棚拍柔灰",
        dict(Contrast2012=14, Highlights2012=-37, Shadows2012=20, Saturation=-25, Vibrance=-7),
    ),
    "presence": Lesson(
        FASHION,
        "彼得·林德伯格",
        "Peter Lindbergh · White Shirts, Malibu, 1988",
        "自然光与人物关系",
        "观察同一组白衬衣在不同姿态、视线和距离里形成的关系。用光线和表情区分人物，保留皮肤、布料的质感。",
        (
            "统一服装色系，选择开阔阴影或侧窗光。",
            "让人物自然交谈，先拍彼此的关系，再靠近拍一个眼神。",
            "检查白衣高光与阴影细节，保留皮肤纹理。",
        ),
        "不用磨皮和造型强调，哪一帧仍然传达出人物之间的关系？",
        "同样的白衬衫，怎样拍出不同的情绪？",
        "中关系 远环境 近视线 中互动 近纹理 中余韵",
        {"明暗跨度": (61, 3), "边缘干净": (70, 2), "留白": (38, 3), "亮度": (55, 2)},
        "柔光黑白",
        dict(Contrast2012=8, Highlights2012=-46, Shadows2012=26, Saturation=-100, GrainAmount=25),
    ),
    "world": Lesson(
        FASHION,
        "蒂姆·沃克",
        "Tim Walker · Wonderful Things, V&A, 2019",
        "置景与色彩叙事",
        "观察一件物品怎样成为反复出现的视觉线索。思考尺度变化和布景怎样展现衣服，同时让全组保持同一种想象。",
        (
            "挑一件廉价道具，画出它与服装的大小关系。",
            "用一对主色布置场景，分别拍全景、动作与细节。",
            "换一个距离让道具再次出现，检查它有没有抢走造型的重点。",
        ),
        "道具在首尾两张中的作用有何变化？哪张最能交代造型？",
        "一件普通道具，怎样串起一组时尚照片？",
        "远开场 近信物 中人物 远变奏 近呼应 中谢幕",
        {"色相丰富": (73, 3), "亮度": (69, 2), "分区纹理": (74, 2), "饱和度": (40, 3)},
        "布景粉彩",
        dict(
            Exposure2012=0.18,
            Contrast2012=-18,
            Highlights2012=-38,
            Shadows2012=32,
            Saturation=-12,
            Vibrance=16,
            SplitToningShadowHue=254,
            SplitToningShadowSaturation=12,
            SplitToningHighlightHue=49,
            SplitToningHighlightSaturation=16,
        ),
    ),
}
TONES = {lesson.tone: lesson.params for lesson in LESSONS.values()}
SHOTS = ("远景", "中景", "近景")


def study_recipe(key, amount=100):
    if key not in LESSONS or not 0 <= amount <= 100:
        raise ValueError("请选择练习和 0 至 100 的配方强度")
    lesson = LESSONS[key]
    return dict(
        name=lesson.tone,
        amount=amount,
        params=dict(lesson.params),
        protect=lesson.params.get("Saturation") != -100,
    )


def active(state):
    return LESSONS.get(state.get("study", {}).get("key"))


def shot(state, k):
    manual = state["edits"].get(k, {}).get("shot")
    if manual in SHOTS:
        return manual, "手工"
    seen = state["ai"].get(k, {}).get(state["purpose"], {}).get("shot")
    if seen in SHOTS:
        return seen, "AI"
    return "待核对", ""


def role(lesson, i, n):
    parts = lesson.sequence.split()
    token = parts[round(i * (len(parts) - 1) / max(1, n - 1))]
    return token[1:], token[0] + "景"


def signals(f):
    cx, cy = f["center"]
    return {
        "留白": round(f["empty"] * 100),
        "居中": max(0, round(100 - 180 * hypot(cx - 0.5, cy - 0.5))),
        "竖幅": round(100 * min(1, 0.8 / f["ratio"])),
        "亮度": round(f["brightness"] / 2.55),
        "饱和度": round(f["sat"] / 2.55),
        **f.get("visual", {}),
    }


def study_fit(lesson, f):
    available = signals(f)
    points = [
        (name, available[name], target, weight)
        for name, (target, weight) in lesson.targets.items()
        if name in available
    ]
    weighted = sum(w for *_, w in points)
    if not weighted:
        return None, 0, []
    error = sum(abs(v - t) * w for _, v, t, w in points)
    return round(max(0, 100 - 1.6 * error / weighted)), weighted / 10, points
