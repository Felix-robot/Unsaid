# Tiros

帮两个已经认识的人，找到彼此都愿意走的下一步。

有些话打好了又删掉。在 Tiros 里，每个人有一个自己的 AI 助手 Tiro。先跟它聊，它听出你最想要的那件事；你点了头，它把这件事交给对方的 Tiro，由对方的 Tiro 换成对方听得进去的说法。

比如：小满又跟妈妈吵了一架，因为妈妈问穿没穿秋裤。说着说着，底下其实是想回家吃顿饭。带过去的只有「元旦回家吃饭」，吵架和担心留在小满这边。妈妈跟自己的 Tiro 说过「别跟我说对不起，问我做什么菜就行」，所以她看到的是「元旦小满想回家吃顿饭，你那天方便吗？方便的话想做什么菜？」

试用：<https://tiros.tryalook.cn>（2026 π 客松现场房间 [4FFB2T](https://tiros.tryalook.cn/join/4FFB2T)，注册不用验证码）

## 能做什么

| | |
| --- | --- |
| 跟自己的 Tiro 聊 | 打字或按住说话。聊到了别人，它会问一句「要不要我去问问 TA？」，不点就什么都不发生 |
| 让两个 Tiro 去问 | 它理出最根本的一个请求，给你看过再走。对方的 Tiro 按对方的习惯转告。答应了，记进两个人的日历；不方便，这边只看到「这次没成」 |
| 自己的星球 | 聊过的心情变成星球上的小物件：生气的事是水壶，说不出口的话是石头，高兴的事是花，想着的事是风筝。点开就能接着聊 |
| 别人的星球 | 认识的人各有一颗星球。信箱通向私聊，菜篮子里是 TA 的近况，也可以先跟 TA 的 Tiro 聊两句 |
| 扫码进群 | 写两句自己是谁，Tiro 整理成名片。在群里 @Tiro 说想找什么人，它从群里找，点一下就能私信 |

## 跑起来

需要 [uv](https://docs.astral.sh/uv/) 和 [bun](https://bun.sh/)。不用数据库、不用 Redis、不用任何 key：

```bash
./run.sh              # 打开 http://localhost:8000，终端里会打印群链接、大屏地址和主持人账号
PEOPLE=1 ./run.sh     # 房间里另放三个标着「示例」的账号，一个人也能把流程点完
```

默认用假模型，回答是固定的。要真的对话，在 `.env` 里填任何 OpenAI 兼容的接口（我们用的是 DeepSeek，先思考再回答，回来的 JSON 由程序逐个字段核对，不合格就重问一次；`LLM_PROVIDER=openai`、`LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`）再重开。

完整的一套（Postgres、Redis、后台任务）：

```bash
cp .env.example .env            # 把几处 changethis 都换掉
docker compose up -d --build
docker compose exec api python scripts/open_room.py   # 打印群码；填进 .env 的 STAGE_CODES 后再 up 一次
```

测试：

```bash
cd backend && FASTAPI_ENV=development uv run pytest
```

## 换说法时守什么

写在 [`retell.py`](backend/app/bump/retell.py)：

- 小满这边只交出一件事、一个时间，外加本人明说了别提的话题。担心、心情、气话留在小满这边。
- 妈妈的 Tiro 只用妈妈自己告诉过它的习惯来换说法。小满看不到用了哪一条，也看不到换过的那句。
- 不加事实，不替人道歉、表白、许诺，不劝对方答应。写出来的话由程序核对，不合格就用最朴素的一句代替，不会发不出去。

## 数据在哪

对话存在我们的服务器上，回答由大模型服务商生成。对方能看到的只有你点过头的那个请求。测试里有一条专门查这个：在一个人的私有记忆里埋一串独特的字，走完整个流程，确认它没有出现在别人的卡片和提示词里（[`test_heart.py`](backend/tests/agent/test_heart.py)）。

`backend/app/bump/heart*.py` 是另一个还没开放的功能，默认关着，见 [`heart_config.py`](backend/app/bump/heart_config.py)。

## 递句话的准头

我们自己写了 320 句中文来考 Tiro 听得准不准，其中 57 句留着没用来调，上次对了 54 句。所以话带出去之前，一定要本人点头。

## 目录

| | |
| --- | --- |
| `backend/app/bump/` | 两个 Tiro 碰一下：`inner.py` 先对自己说，`listen.py` 听懂话，`rules.py` 程序定的规矩，`sky.py` 听出该问谁、理出请求，`retell.py` 对方的 Tiro 换说法，`service.py` 递句话 |
| `backend/app/` 其他 | 底座 Tiros：账号、群、私信、Tiro 对话、记忆 |
| `frontend/src/tiros/screens/tiros/` | 和 Tiro 说话的那一页、各种卡片；`Stage.tsx` 是大屏 |
| `backend/tests/` | 测试，外部服务都换成假的 |

这一版是在我们之前写的 Tiros 上做的，黑客松期间新写的主要是 `backend/app/bump/` 和对应的页面。项目脚手架来自 [full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template)（MIT）。
