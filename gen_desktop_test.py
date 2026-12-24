"""随机生成 200 个账号密码的明文 txt，输出到桌面（格式与 App 明文导入一致）。"""
import random
import string
from pathlib import Path

websites = [
    "微信", "QQ", "支付宝", "淘宝", "京东", "拼多多", "抖音", "快手",
    "B站", "微博", "小红书", "知乎", "豆瓣", "网易云音乐", "QQ音乐",
    "酷狗音乐", "腾讯视频", "爱奇艺", "优酷", "芒果TV", "百度",
    "百度网盘", "阿里云", "腾讯云", "华为云", "苹果ID", "微软账号",
    "Steam", "Epic", "Origin", "Uplay", "战网", "英雄联盟", "王者荣耀",
    "和平精英", "原神", "崩坏星穹铁道", "明日方舟", "碧蓝航线", "公主连结", "FGO",
    "中国大学MOOC", "学堂在线", "知网", "12306", "携程", "飞猪", "去哪儿",
    "美团", "饿了么", "滴滴出行", "曹操出行", "T3出行", "哈啰出行",
    "建设银行", "工商银行", "农业银行", "中国银行", "招商银行", "交通银行",
    "邮政储蓄", "民生银行", "浦发银行", "中信银行", "中国移动", "中国联通", "中国电信",
    "社保查询", "公积金", "个人所得税", "电子税务局", "国家电网", "南方电网",
    "企业微信", "钉钉", "飞书", "腾讯会议", "Zoom", "WPS", "百度文库",
    "GitHub", "GitLab", "Gitee", "V2EX", "NodeSeek", "Keep", "大众点评",
    "贝壳找房", "链家", "自如", "懂车帝", "汽车之家", "同花顺", "东方财富",
    "闲鱼", "转转", "探探", "陌陌", "Soul", "网易邮箱", "QQ邮箱", "163邮箱",
    "Gmail", "Outlook", "迅雷", "阿里云盘", "腾讯微云", "115网盘", "夸克网盘",
    "腾讯文档", "石墨文档", "金山文档", "Notion", "剪映", "Canva", "Navicat",
    "Xshell", "FinalShell", "VSCode", "IDEA", "PyCharm", "Docker Hub", "NPM",
    "PyPI", "小米商城", "华为商城", "OPPO商城", "vivo商城", "荣耀商城",
    "联想官网", "戴尔官网", "惠普官网", "华硕官网", "拯救者", "ROG", "TapTap",
    "Steam社区", "Epic Games", "GOG", "育碧", "EA App", "盒马鲜生", "山姆会员店",
]


def gen_password(length: int = 12) -> str:
    chars = string.ascii_letters + string.digits + "!@#$%^&*"
    return "".join(random.choice(chars) for _ in range(length))


def gen_account() -> str:
    t = random.choice(["phone", "email", "user", "number"])
    if t == "phone":
        return f"1{random.choice(['3', '5', '7', '8', '9'])}{random.randint(0, 9)}{random.randint(10000000, 99999999)}"
    if t == "email":
        user = random.choice(["aifuxing", "test", "user", "admin", "rongben"])
        num = random.randint(100, 9999)
        domain = random.choice(["qq.com", "163.com", "gmail.com", "outlook.com", "126.com", "foxmail.com"])
        return f"{user}{num}@{domain}"
    if t == "user":
        return f"user_{random.randint(10000, 99999)}"
    return str(random.randint(1000000000, 9999999999))


def main(count: int = 200) -> Path:
    lines: list[str] = []
    used: set[str] = set()
    for _ in range(count):
        base = random.choice(websites)
        site, n = base, 1
        while site in used:
            n += 1
            site = f"{base}{n}"
        used.add(site)

        lines.append(f"=== {site} ===")
        lines.append(f"  账号: {gen_account()}")
        lines.append(f"  密码: {gen_password(random.randint(8, 16))}")
        if random.random() < 0.3:
            url = random.choice(["https://www.baidu.com", "https://www.qq.com", "https://www.163.com", ""])
            lines.append(f"  登录网址: {url}")
        if random.random() < 0.4:
            note = random.choice(["常用", "工作", "私人", "备用", "测试", ""])
            lines.append(f"  备注: {note}")
        lines.append("")

    desktop = Path.home() / "Desktop"
    if not desktop.exists():
        desktop = Path.home() / "桌面"
    out = desktop / "测试账号密码_200条.txt"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"已生成 {count} 条 -> {out}")
    return out


if __name__ == "__main__":
    main()
