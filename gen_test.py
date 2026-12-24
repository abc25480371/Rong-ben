"""生成200条测试密码数据"""
import random
import string

websites = [
    "微信", "QQ", "支付宝", "淘宝", "京东", "拼多多", "抖音", "快手",
    "B站", "微博", "小红书", "知乎", "豆瓣", "网易云音乐", "QQ音乐",
    "酷狗音乐", "腾讯视频", "爱奇艺", "优酷", "芒果TV", "B站大会员",
    "百度", "百度网盘", "阿里云", "腾讯云", "华为云", "苹果ID",
    "微软账号", "Steam", "Epic", "Origin", "Uplay", "战网",
    "英雄联盟", "王者荣耀", "和平精英", "原神", "崩坏星穹铁道",
    "明日方舟", "碧蓝航线", "公主连结", "FGO",
    "中国大学MOOC", "学堂在线", "知网", "万方",
    "12306", "携程", "飞猪", "去哪儿", "美团", "饿了么", "百度外卖",
    "滴滴出行", "曹操出行", "T3出行", "哈啰出行", "青桔骑行",
    "建设银行", "工商银行", "农业银行", "中国银行", "招商银行",
    "交通银行", "邮政储蓄", "民生银行", "浦发银行", "中信银行",
    "中国移动", "中国联通", "中国电信",
    "社保查询", "公积金", "个人所得税", "电子税务局",
    "国家电网", "南方电网", "燃气公司", "自来水公司",
    "淘宝商家", "拼多多商家", "抖音商家", "京东商家",
    "企业微信", "钉钉", "飞书", "腾讯会议", "Zoom",
    "WPS", "百度文库", "豆丁网", "道客巴巴",
    "GitHub", "GitLab", "Gitee", "Stack Overflow",
    "V2EX", "NodeSeek", "Linux.do", "恩山无线论坛",
    "Chiphell", "什么值得买", "张大妈",
    "Keep", "悦跑圈", "咕咚", "薄荷健康",
    "下厨房", "美食杰", "大众点评",
    "贝壳找房", "链家", "自如", "安居客",
    "懂车帝", "汽车之家", "易车", "太平洋汽车",
    "虎扑", "直播吧", "懂球帝", "腾讯体育",
    "同花顺", "东方财富", "雪球", "蚂蚁财富",
    "天天基金", "且慢", "蛋卷基金",
    "闲鱼", "转转", "找靓机", "爱回收",
    "拼多多百亿补贴", "淘宝特价版", "1688",
    "闲鱼卖家", "转转卖家",
    "探探", "陌陌", "Soul", "珍爱网",
    "网易邮箱", "QQ邮箱", "163邮箱", "Gmail", "Outlook",
    "金山邮箱", "企业邮箱",
    "迅雷", "百度网盘", "阿里云盘", "腾讯微云", "115网盘",
    "夸克网盘", "迅雷云盘", "123云盘",
    "腾讯文档", "石墨文档", "飞书文档", "金山文档",
    "Notion", "Obsidian", "Logseq",
    "剪映", "CapCut", "PR", "AE", "PS",
    "Canva", "稿定设计", "创客贴", "图怪兽",
    "Navicat", "Xshell", "FinalShell", "Putty",
    "VSCode", "JetBrains", "IDEA", "PyCharm", "WebStorm",
    "Docker Hub", "NPM", "PyPI", "Maven",
    "微信公众号", "微信小程序", "视频号",
    "抖音号", "快手号", "小红书号",
    "斗鱼", "虎牙", "B站直播", "YY",
    "虎牙主播", "斗鱼主播",
    "BOSS直聘", "智联招聘", "前程无忧", "猎聘",
    "拉勾网", "51job", "实习僧",
    "美团外卖", "饿了么商家", "美团商家",
    "盒马鲜生", "山姆会员店", "Costco", "永辉超市",
    "沃尔玛", "家乐福", "大润发", "华润万家",
    "屈臣氏", "万宁", "丝芙兰",
    "耐克官网", "阿迪达斯官网", "优衣库", "ZARA",
    "H&M", "GAP", "UR", "太平鸟",
    "小米商城", "华为商城", "OPPO商城", "vivo商城",
    "荣耀商城", "realme商城", "一加商城",
    "联想官网", "戴尔官网", "惠普官网", "华硕官网",
    "机械革命", "拯救者", "ROG", "外星人",
    "拼多多商家后台", "淘宝商家后台", "抖音商家后台",
    "微信支付商户", "支付宝商户", "银联商务",
    "微信公众号平台", "微信公众平台", "小程序后台",
    "开放平台", "开发者平台", "应用商店",
    "小米应用商店", "华为应用市场", "OPPO软件商店", "vivo应用商店",
    "应用宝", "360手机助手", "百度手机助手",
    "豌豆荚", "TapTap", "好游快爆",
    "Steam社区", "Epic Games", "GOG", "育碧",
    "Rockstar", "Bethesda", "EA App",
    "《原神》账号", "《崩铁》账号", "《绝区零》账号",
    "《鸣潮》账号", "《明日方舟》账号", "《蔚蓝档案》账号",
    "《碧蓝档案》账号", "《FGO》账号", "《公主连结》账号",
]

def gen_password(length=12):
    chars = string.ascii_letters + string.digits + "!@#$%^&*"
    return ''.join(random.choice(chars) for _ in range(length))

def gen_account(site):
    types = ['phone', 'email', 'user', 'number']
    t = random.choice(types)
    if t == 'phone':
        return f"1{random.choice(['3','5','7','8','9'])}{random.randint(0,9)}{random.randint(10000000,99999999)}"
    elif t == 'email':
        user = random.choice(['aifuxing', 'test', 'user', 'admin', 'rongben'])
        num = random.randint(100, 9999)
        domain = random.choice(['qq.com', '163.com', 'gmail.com', 'outlook.com', '126.com', 'foxmail.com'])
        return f"{user}{num}@{domain}"
    elif t == 'user':
        return f"user_{random.randint(10000,99999)}"
    else:
        return str(random.randint(1000000000, 9999999999))

lines = []
used = set()
for i in range(200):
    site = random.choice(websites)
    base = site
    n = 1
    while site in used:
        n += 1
        site = f"{base}{n}"
    used.add(site)

    lines.append(f"=== {site} ===")
    lines.append(f"  账号: {gen_account(site)}")
    lines.append(f"  密码: {gen_password(random.randint(8, 16))}")

    if random.random() < 0.3:
        url = random.choice(['https://www.baidu.com', 'https://www.qq.com', 'https://www.163.com', ''])
        lines.append(f"  登录网址: {url}")
    if random.random() < 0.4:
        note = random.choice(['常用', '工作', '私人', '备用', '测试', ''])
        lines.append(f"  备注: {note}")
    lines.append("")

with open(r"E:\App\我的密码本\测试数据_200条.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print(f"已生成 200 条测试数据")
