# VYROX / Merger — استوديو فيديو مجاني محليًا

المسار المعتمد لإنشاء الفيديوهات هو **الاستوديو المحلي المجاني** في `scripts/free_video_studio.py`. لا يعتمد على أي مزود توليد سحابي مدفوع. يُنتج MP4 محليًا، ويُجدول النشر إلى YouTube مباشرة من الملف المحلي عبر واجهة YouTube الرسمية. Facebook منفصل وغير مطلوب لدورة YouTube اليومية.

## إنشاء فيديو مجاني على Windows

- **الحركة:** يبحث أولًا عن لقطات فيديو فعلية من Wikimedia Commons بترخيص CC0 أو Public Domain أو CC BY، وينزّلها ويقصّها لتناسب مدة التعليق. إذا لم يجد لقطة مناسبة، يستخدم صورة مرخصة مع حركة كاميرا متحركة.
- **التعليق العربي:** Edge TTS عبر الإنترنت دون مفتاح API؛ يعتمد على توفر الخدمة وقد تتغير إتاحتها.
- **المونتاج والترجمة والحركة:** FFmpeg محليًا على جهاز Windows.
- **الإخراج:** MP4 بدقة 720p، أفقي أو Shorts عمودي. يبقى الملف محليًا، ويُستخدم مباشرة في جدولة YouTube دون خدمة رفع أو جدولة وسيطة.

افتح `examples/free-video-project.json` وعدّل نص المشاهد وكلمات البحث الإنجليزية، ثم نفّذ:

```powershell
.\scripts\run-free-video.ps1
```

دليل الإعداد الكامل: [docs/free-video-studio-ar.md](docs/free-video-studio-ar.md).

**مهم:** هذا المسار يفضّل لقطات فيديو حقيقية متحركة مرخصة، ويستخدم الصور المتحركة بحركة كاميرا كخيار احتياطي. ليس نموذجًا لتوليد لقطات اصطناعية جديدة من النص.

## خادم MCP القديم

يظل خادم MCP موجودًا لأعمال إدارة المهام ودمج المقاطع. أداتا `generate_image` و`generate_video` معطّلتان في وضع التكلفة الصفرية. استخدم الاستوديو المحلي أعلاه لإنشاء فيديو جديد.

## المعمارية

تطبيق **Next.js 16** واحد فيه جزءان:

- **خادم MCP** على المسار `/mcp` (نقل Streamable HTTP حسب مواصفات MCP) يعرض **5 أدوات** يستدعيها نموذج الذكاء الاصطناعي من أي عميل (ChatGPT Connectors / Claude Desktop / Cursor / Windsurf / Cline / GPT Agents SDK).
- **واجهة ويب عربية RTL** على المسار `/`. واجهات إدارة المفاتيح والمهام محمية برمز وصول مشترك؛ يجب استخدام عميل موثوق يرسل ترويسة Authorization.

قاعدة البيانات: **Turso (libsql)** عبر Prisma Client + `@prisma/adapter-libsql`.

خدمة WebSocket مصغّرة على المنفذ 3003 (`mini-services/ws-bus`) لبثّ تقدّم المهام حيًا.

## القواعد الجوهرية (مُطبَّقة في الكود)

- **لا يُنزَّل أي ملف وسائط على السيرفر** — نرسل الروابط للمزود ونخزّن روابط النتائج فقط في Turso. الملفات تبقى على بنية المزود أو خدمة الدمج.
- **سياسة التكلفة الصفرية:** تم تعطيل KIE والتبديل التلقائي بين المفاتيح؛ لا يُرسل أي طلب توليد مدفوع ولا يُسمح بالانتقال لمفتاح آخر عند فشل المزود. يلزم دمج مزود مجاني فعلي قبل تفعيل التوليد.
- **التوليد غير متزامن**: كل أداة تُعيد `task_id` فورًا، والعميل يستدعي `get_task` كل ~10 ثوانٍ حتى `status="succeeded"`.

## الأدوات الخمس

| الاسم | الوصف | المُخرجات |
| --- | --- | --- |
| `generate_image` | معطّلة في وضع التكلفة الصفرية | تعيد حالة disabled ولا تنشئ مهمة |
| `generate_video` | معطّلة في وضع التكلفة الصفرية | تعيد حالة disabled ولا تنشئ مهمة |
| `merge_videos` | دمج عدة روابط فيديو بالترتيب | `{ task_id, status: "queued", progress: 0 }` |
| `get_task` | استعلام عن مهمة | `{ task_id, status, progress, result_url?, error? }` |
| `list_recent_tasks` | آخر 20 مهمة | `{ tasks: [{ task_id, type, status, ... }] }` |

## الإعداد المحلي

```bash
# 1. انسخ متغيرات البيئة واملأها
cp .env.example .env

# 2. ثبّت الحزم
bun install

# 3. أنشئ الجداول على Turso (مباشرة عبر libsql، لا عبر prisma db push)
bun run scripts/init-turso.ts

# 4. شغّل السيرفر + خدمة WebSocket
bun run dev        # http://localhost:3000
# خدمة WS تُشغَّل تلقائيًا من .zscripts/dev.sh
```

## الأمان والاتصال

نقطة MCP ومسارات `/api/keys` و`/api/tasks` تتطلب ترويسة:
`Authorization: Bearer <STUDIO_WORKER_TOKEN>`.

- يجب ضبط `STUDIO_WORKER_TOKEN` كمتغير سري في بيئة Vercel Preview قبل اختبار فرع المعاينة، ثم ضبطه في Production قبل ترقية الإصدار.
- يجب أن يكون الرمز عشوائيًا بطول 32 حرفًا على الأقل. لا تضعه في المستودع أو في ملفات الواجهة أو في محادثة عامة.
- لا تضع الرمز في كود المتصفح أو إعدادات عميل غير موثوق؛ استخدم مخزن الأسرار في العميل أو خادمًا وسيطًا موثوقًا.
- خدمة WebSocket الاختيارية على المنفذ 3003 تتطلب الرمز نفسه في ترويسة Bearer أو Cookie الجلسة، ولا تسمح بأصول Cross-Origin إلا عند ضبط `WS_ALLOWED_ORIGIN` صراحةً.
- لا تسمح هذه المسارات بالوصول المجهول. نقطة `/api/health` فقط عامة.
- لوحة التحكم `/` تعرض نموذج دخول، ثم تحفظ الرمز في Cookie من نوع HttpOnly وSameSite=Strict لمدة 8 ساعات. لا تضع الرمز في كود المتصفح.
- عميل MCP يجب أن يدعم إرسال ترويسة Bearer. إتاحة Custom MCP في ChatGPT تعتمد على الخطة وإعدادات الحساب؛ لا تفترض أن رابطًا عامًا وحده يكفي.

## الإعداد في العملاء

كل عميل MCP يحتاج رابط نقطة النهاية ورمز Bearer في إعدادات الأسرار الخاصة به:

```
https://YOUR_DOMAIN/mcp
```

### Claude Desktop (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "media-gen": {
      "url": "https://YOUR_DOMAIN/mcp",
      "headers": { "Authorization": "Bearer <STUDIO_WORKER_TOKEN>" }
    }
  }
}
```

### Cursor (`~/.cursor/mcp.json`)

```json
{
  "mcpServers": {
    "media-gen": { "url": "https://YOUR_DOMAIN/mcp" }
  }
}
```

### Windsurf (`~/.codeium/windsurf/mcp_config.json`)

```json
{
  "mcpServers": {
    "media-gen": {
      "serverUrl": "https://YOUR_DOMAIN/mcp",
      "headers": { "Authorization": "Bearer <STUDIO_WORKER_TOKEN>" }
    }
  }
}
```

### Cline (`cline_mcp_settings.json`)

```json
{
  "mcpServers": {
    "media-gen": {
      "url": "https://YOUR_DOMAIN/mcp",
      "headers": { "Authorization": "Bearer <STUDIO_WORKER_TOKEN>" },
      "alwaysAllow": ["merge_videos","get_task","list_recent_tasks"]
    }
  }
}
```

### GPT Agents SDK (Python)

```python
import os
from agents import Agent, Runner
from agents.mcp import MCPServerStreamableHttp

mcp = MCPServerStreamableHttp(params={
    "url": "https://YOUR_DOMAIN/mcp",
    "headers": {"Authorization": f"Bearer {os.environ['STUDIO_WORKER_TOKEN']}"},
})
agent = Agent(name="vyrox-media-agent", instructions="استخدم الدمج واستعلام المهام فقط.", mcp_servers=[mcp])
result = Runner.run_sync(agent, "اعرض حالة آخر المهام")
print(result.final_output)
```

### ChatGPT Connectors

إتاحة Custom MCP في ChatGPT تعتمد على الخطة. خطة Free لا تدعم إضافة خادم MCP مخصص مباشرة؛ لا تستخدم الرابط دون ترويسة Bearer ومصادقة مدعومة.

## نقاط النهاية

| المسار | الطريقة | الوصف |
| --- | --- | --- |
| `/` | GET | الواجهة العربية (RTL) |
| `/mcp` | POST/GET/DELETE | MCP؛ يتطلب Bearer token |
| `/api/keys` | GET/POST | بيانات المفاتيح؛ GET يتطلب Bearer token وPOST معطّل |
| `/api/keys/[id]` | PATCH/DELETE | يتطلب Bearer token |
| `/api/tasks` | GET | قائمة المهام؛ يتطلب Bearer token |
| `/api/tasks/[id]` | GET | تفاصيل مهمة؛ يتطلب Bearer token |
| `/api/health` | GET | فحص صحة الخدمة |
| `ws://host/?XTransformPort=3003` | WebSocket | بثّ تقدّم المهام |

## مزودو التوليد وسياسة التكلفة

- **kie.ai:** معطّل عمدًا بموجب سياسة التكلفة الصفرية. لا يتم إرسال طلبات توليد إليه.
- **tmpfiles.org:** ما زال مستخدمًا لاستضافة ناتج الدمج؛ راجع شروطه واحتفظ بنسخة محلية من الملفات المهمة.
- لا يُسمح بتفعيل أي مزود مدفوع أو استهلاك رصيد تلقائيًا.

## التقنيات

- Next.js 16 + Turbopack + App Router
- TypeScript 5
- Tailwind CSS 4 + shadcn/ui (تخصيص دافئ بدل الأزرق/البنفسجي)
- Prisma 6 + `@prisma/adapter-libsql` (Turso)
- `@modelcontextprotocol/sdk` 1.32
- socket.io 4 + socket.io-client (خدمة مصغّرة على المنفذ 3003)
- ffmpeg 7 (لدمج المقاطع عبر `child_process`)
- zod 4 للتحقق من مُدخلات الأدوات

## ملاحظات

- الجداول تُنشأ عبر `scripts/init-turso.ts` (وليس `prisma db push`) لأن SQLite CLI لا يقبل روابط libsql. Prisma Client يستخدم محوّل libsql في runtime.
- خدمة الدمج تنزّل المقاطع إلى `/tmp` مؤقتًا، تدمجها عبر ffmpeg، ترفع النتيجة إلى tmpfiles.org، ثم تنظّف `/tmp`. هذا هو «خدمة الدمج» المسموح لها بمعالجة الملفات عابرةً.
- المهام المعلّقة (queued/running) لأكثر من 30 دقيقة تُسترجع تلقائيًا كـ failed بواسطة خدمة WS كل دقيقتين.

## اختيار الموضوع تلقائيًا

لإنشاء فيديو بموضوع عربي يختاره النظام من كتالوج العلوم والتقنية، مع كتابة السيناريو وكلمات البحث وبيانات SEO، شغّل:

```powershell
.\scripts\run-free-video.ps1 -AutoTopic
```

لتحديد المجال أضف `-TopicCategory science` أو `-TopicCategory technology`. يسجل النظام الموضوعات المستخدمة في `media-output/topic-history.json` لتقليل التكرار. الاختيار تحريري من كتالوج محلي، وليس بيانات ترند أو حجم بحث مباشر.
