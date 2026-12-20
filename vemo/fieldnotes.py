"""Reading list with original exercises. Opening a source is always opt-in."""

from typing import NamedTuple


class Study(NamedTuple):
    group: str
    source: str
    title: str
    action: str
    url: str


STUDIES = (
    Study(
        "日系自然光",
        "酒井貴弘 · GENIC",
        "半逆光的皮肤",
        "先保住头发边缘的光，再把脸部中间调提到能看清眼神的位置。",
        "https://genic-web.com/articles/9097908",
    ),
    Study(
        "日系自然光",
        "酒井貴弘 · GENIC",
        "光向与轮廓",
        "比较侧光、正面光下的鼻侧和脸颊投影，保留能解释光源的阴影。",
        "https://genic-web.com/articles/7607521",
    ),
    Study(
        "日系自然光",
        "酒井貴弘 · Nikon",
        "城市街头",
        "构图先选背景中一块安静的区域，等人物的头部进入它。",
        "https://nij.nikon.com/nicostop/entry/lifestyle/item/2020/01/10/1",
    ),
    Study(
        "日系自然光",
        "酒井貴弘 · Nikon",
        "50 毫米视角",
        "同一位置分别拍半身和带环境的中景，比较取景距离对亲近感的影响。",
        "https://nij.nikon.com/nicostop/entry/lifestyle/favoritelens/2020/10/21/1",
    ),
    Study(
        "日系自然光",
        "500px",
        "自然光与后期",
        "选相邻两张，只在其中一张提亮眼周，检查手臂和面颊是否还在同一束光中。",
        "https://iso.500px.com/natural-light-retouching-portrait-photo-tutorial/",
    ),
    Study(
        "日系自然光",
        "500px",
        "发丝逆光",
        "让太阳藏在头发后，再横移半步，看头发边线和雾化的变化。",
        "https://iso.500px.com/backlighting-basics-seven-tips-for-the-perfect-glow/",
    ),
    Study(
        "日系自然光",
        "500px",
        "窗光",
        "让肩膀朝向窗户，脸缓慢转向镜头，挑远侧眼睛还有亮点的瞬间。",
        "https://iso.500px.com/window-light-portrait-photography-capture-stunning-portraits-at-home/",
    ),
    Study(
        "日系自然光",
        "Unsplash",
        "白裙和肩头日光",
        "以肩头亮面作参照，比较白裙亮部的褶皱和肤色的过渡。",
        "https://unsplash.com/photos/woman-in-white-dress-with-sunlight-on-her-shoulder-lYPvYCz3cUw",
    ),
    Study(
        "日系自然光",
        "Unsplash",
        "白裙与远处的路",
        "缩到手机尺寸，检查道路尽头有没有比人物更抢眼。",
        "https://unsplash.com/photos/woman-in-white-dress-standing-on-a-rural-road-FnrLDS691BE",
    ),
    Study(
        "港风与夜色",
        "夏永康 · Aperture",
        "电影剧照的空隙",
        "同一场景留一张动作前的停顿和一张动作后的表情，再比较哪个更有余味。",
        "https://aperture.org/editorial/how-wing-shya-captured-the-mood-of-wong-kar-wais-films/",
    ),
    Study(
        "港风与夜色",
        "王家卫 · BFI",
        "情绪与视线",
        "让目光落在画外，留下另外一个人可能出现的空位。",
        "https://www.bfi.org.uk/features/mood-love-wong-kar-wai-emotion",
    ),
    Study(
        "港风与夜色",
        "夏永康 · Lomography",
        "胶片与现场",
        "先关闭额外颗粒，确认环境色和人物关系已经成立，再决定颗粒强度。",
        "https://www.lomography.hk/magazine/352764-making-your-way-into-analogue-photography-a-conversation-with-wing-shya",
    ),
    Study(
        "港风与夜色",
        "夏永康 · NOWNESS",
        "人物在空间中的停顿",
        "把靠墙、倚栏和迈步三种姿态排成一行，只保留关系最自然的一张。",
        "https://www.nowness.com/articles/photographers-in-focus-wing-shya/",
    ),
    Study(
        "港风与夜色",
        "Unsplash",
        "红蓝混光与眼镜",
        "比较有无镜片反光的帧，避开盖住眼睛的灯带。",
        "https://unsplash.com/photos/woman-with-glasses-illuminated-by-red-and-blue-light-yFgjgpASPgo",
    ),
    Study(
        "港风与夜色",
        "Unsplash",
        "夜间霓虹人像",
        "保留背景的现场色，单独校正脸颊被染脏的部分。",
        "https://unsplash.com/photos/woman-portrait-in-neon-light-Fy10ZoVtXmo",
    ),
    Study(
        "港风与夜色",
        "Unsplash",
        "数字灯牌与人",
        "缩图检查最亮的数字和五官是否挤在同一处。",
        "https://unsplash.com/photos/woman-in-front-of-glowing-red-digital-numbers-a_x7n3KFeEY",
    ),
    Study(
        "港风与夜色",
        "马格南 · Harry Gruyaert",
        "用色块分空间",
        "把画面看成三块颜色，找到支撑人物而又不会抢戏的主色。",
        "https://www.magnumphotos.com/photographer/harry-gruyaert/",
    ),
    Study(
        "时装与封面",
        "Vogue Hong Kong",
        "香港摄影师与造型",
        "对照同一个摄影师拍的内页和封面，找出服装、视线与留白的不同任务。",
        "https://www.voguehk.com/zh/article/fashion/hongkong-photographers-shape-who-the-fashion-scene/",
    ),
    Study(
        "时装与封面",
        "FUDGE",
        "白色连衣裙",
        "对照街拍里白色面料和配饰的关系，检查肩带是否切断颈部线条。",
        "https://fudge.jp/worldsnap/tokyo/6566/",
    ),
    Study(
        "时装与封面",
        "Vogue Taiwan",
        "复古与未来",
        "锁住服装轮廓，只改变环境冷暖，判断造型的年代感来自哪里。",
        "https://www.vogue.com.tw/article/2026-january-cover",
    ),
    Study(
        "时装与封面",
        "Vogue Taiwan · Cho Gi-Seok",
        "造型与画面秩序",
        "只允许一个视觉焦点，检查妆面、道具和背景谁先被看见。",
        "https://www.vogue.com.tw/article/2026-april-cover-cho-gi-seok",
    ),
    Study(
        "时装与封面",
        "Vogue Taiwan",
        "双人封面",
        "把两个人当作一条形状，观察肩线、空隙和视线相接的位置。",
        "https://www.vogue.com.tw/entertainment/article/oct-cover",
    ),
    Study(
        "时装与封面",
        "Vogue Taiwan",
        "运动与力量",
        "先看四肢轮廓和重心，再看面部。挑选手脚都能说明动作的瞬间。",
        "https://www.vogue.com.tw/entertainment/article/coverstory-june",
    ),
    Study(
        "时装与封面",
        "Vogue Taiwan",
        "多版封面的差异",
        "把不同封面并排缩小，观察人物面积、背景明度和裁切差异。",
        "https://www.vogue.com.tw/fashion/galerie/vogue-creativity-covers",
    ),
    Study(
        "时装与封面",
        "Vogue Taiwan",
        "人物与花材",
        "让植物停在发丝外侧，避免枝叶在嘴角、眼睛处出现切线。",
        "https://www.vogue.com.tw/entertainment/article/2021-april-cover",
    ),
    Study(
        "环境与构图",
        "宁思潇潇 · 摄影笔记",
        "一张照片的拍摄思路",
        "先写下想让观众最先看见的东西，再检查取景、曝光、虚实和构图是否一致。",
        "https://www.bilibili.com/video/BV1Ar4y1Q7Uu/",
    ),
    Study(
        "环境与构图",
        "摄影笔记 · 人民邮电出版社",
        "透视与距离",
        "同一人物大小，比较近处广角和远处长焦的空间关系，记录最适合的拍摄距离。",
        "https://detail.youzan.com/show/goods?alias=26wiimo563ezl&from_source=gbox_seo",
    ),
    Study(
        "环境与构图",
        "摄影笔记 · 宁思潇潇",
        "从评片到重拍",
        "每张只写一条下次能在现场改变的动作，优先改机位、朝向或时机。",
        "https://read.douban.com/reader/ebook/23480765/?from=book",
    ),
    Study(
        "环境与构图",
        "马格南 · Alex Webb",
        "多层空间与光",
        "用前景、人物和远景讲清三层关系，避免背景线条穿过面部。",
        "https://www.magnumphotos.com/arts-culture/alex-webb-the-suffering-of-light/",
    ),
    Study(
        "环境与构图",
        "500px",
        "用环境说明人物",
        "拿掉环境再看一次，若故事变弱就保留远景。",
        "https://iso.500px.com/capturing-meaningful-narratives-with-environmental-portraits/",
    ),
    Study(
        "环境与构图",
        "500px",
        "边框与留白",
        "试着切掉最空的一侧，比较视线还有没有去处。",
        "https://iso.500px.com/composing-for-mood-minimalism-framing-and-negative-space/",
    ),
    Study(
        "环境与构图",
        "500px",
        "极简人像",
        "去掉一个装饰元素，观察手势、表情能否独立撑起画面。",
        "https://iso.500px.com/authenticity-in-minimalist-portraits/",
    ),
    Study(
        "环境与构图",
        "Unsplash",
        "白裙和红色台阶",
        "比较栏杆斜线、裙摆和腿部线条的交点，减少边缘重叠。",
        "https://unsplash.com/photos/woman-in-white-dress-sitting-on-red-staircase-50ZoDYOHwHc",
    ),
    Study(
        "环境与构图",
        "Unsplash",
        "沿楼梯走动",
        "在运动前后找脚步最清楚的一张，检查楼梯转角和人物重心。",
        "https://unsplash.com/photos/a-woman-walking-down-a-flight-of-stairs-UE04nFCgDUE",
    ),
    Study(
        "肌肤与布光",
        "Retouching Academy",
        "微观明暗过渡",
        "先处理局部色斑和小阴影，保留颧骨、鼻翼、下颌原来的大面转折。",
        "https://retouchingacademy.com/dodge-burn-working-with-micro-transitions/",
    ),
    Study(
        "肌肤与布光",
        "Retouching Academy",
        "双曲线修饰",
        "放大修小瑕疵，退回全图判断面部是否仍然立体。",
        "https://retouchingacademy.com/retouching-skin-with-dodging-and-burning/",
    ),
    Study(
        "肌肤与布光",
        "Lindsay Adler · Profoto",
        "白色与银色雷达罩",
        "比较反光面积和边缘硬度，分辨妆面的高光和干扰性的油光。",
        "https://www.profoto.com/us/en/still-photography/tips-tricks/choose-between-white-and-silver-beauty-dish",
    ),
    Study(
        "肌肤与布光",
        "Adobe Lightroom Classic",
        "分区蒙版",
        "把脸、身体、衣服和背景分开处理，检查边缘与脖子的衔接。",
        "https://helpx.adobe.com/lightroom-classic/desktop/process-and-develop-photos/masking.html",
    ),
    Study(
        "肌肤与布光",
        "Evoto",
        "均匀与塑形",
        "先均匀肤色，再单独切换光影塑形，检查五官能否保持辨识度。",
        "https://support.evoto.ai/portrait-retouching-module-skin-retouching/",
    ),
    Study(
        "肌肤与布光",
        "500px",
        "人像布光",
        "固定表情改变灯位，观察眼神光、鼻影和脸颊亮面如何移动。",
        "https://iso.500px.com/portrait-lighting-tips/",
    ),
    Study(
        "组照与选片",
        "马格南 · Contact Sheets",
        "从连拍中选择",
        "先看完整接触印样，再挑动作转折。记录被淘汰的相邻帧为什么不合适。",
        "https://www.magnumphotos.com/theory-and-practice/magnum-photographers-contact-sheets-the-images-behind-the-image/",
    ),
    Study(
        "组照与选片",
        "马格南 · Alec Soth",
        "摄影叙事",
        "给开场、中段和收尾各安排一个问题，抽掉中间一张再读顺序。",
        "https://www.magnumphotos.com/learn/course/alec-soth-photographic-storytelling/",
    ),
    Study(
        "组照与选片",
        "马格南 · Alec Soth",
        "人物与地点",
        "把环境肖像和安静的局部交替摆放，检查是否还需要一张近景。",
        "https://www.magnumphotos.com/photographer/alec-soth",
    ),
    Study(
        "组照与选片",
        "500px",
        "自然瞬间",
        "把动作开始、完成、放松三格并排，分别看手指和视线。",
        "https://iso.500px.com/15-tips-beautiful-candid-portraits-stand/",
    ),
    Study(
        "组照与选片",
        "PPR10K · CVPR",
        "人物与组照一致性",
        "同一束光下比对脸、衣服和头发的连续性，允许不同场景保留色温差。",
        "https://openaccess.thecvf.com/content/CVPR2021/papers/Liang_PPR10K_A_Large-Scale_Portrait_Photo_Retouching_Dataset_With_Human-Region_Mask_CVPR_2021_paper.pdf#page=4",
    ),
    Study(
        "组照与选片",
        "PPS · 个人风格研究",
        "同图偏好判断",
        "同一个画面隐藏配方、打乱左右顺序，允许拒选，再按不同光线统计。",
        "https://hello-jinwoo.github.io/pps/",
    ),
    Study(
        "组照与选片",
        "Imagen",
        "回看最终调色",
        "比较自动版与最终手修版，把被反复纠正的偏色单独记下。",
        "https://support.imagen-ai.com/hc/en-us/articles/20420383065373-Add-final-edits-to-train-your-AI-Profile",
    ),
    Study(
        "组照与选片",
        "ICCV · 个性化美学",
        "验证偏好",
        "将一整次拍摄留出测试，避免同次连拍同时用于学习和评估。",
        "https://openaccess.thecvf.com/content_ICCV_2017/papers/Ren_Personalized_Image_Aesthetics_ICCV_2017_paper.pdf#page=1",
    ),
)


def find_studies(group="", query=""):
    terms = query.casefold().split()
    return [
        r
        for r in STUDIES
        if (not group or group == r.group) and all(t in " ".join(r).casefold() for t in terms)
    ]
