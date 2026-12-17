"""Intelix Telegram store. Python 3.10+."""
import os, json, sqlite3, time, urllib.request, logging

TOKEN=os.getenv('BOT_TOKEN','')
ADMIN=int(os.getenv('ADMIN_ID','0'))
CONTACT='@InteliX_Plus'
URL='https://market-intelix.fineocean1024.chatgpt.site/?source=keyboard'
NAMES=['ChatGPT','Claude','Grok','Gemini']
RUB=[1999,1899,2499,2299]
db=sqlite3.connect(os.getenv('DB','intelix.db'))
db.row_factory=sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS clients(uid INTEGER PRIMARY KEY, ref INTEGER, promo TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY,uid INTEGER,items TEXT,rub INTEGER,stars INTEGER,days INTEGER,status TEXT,charge TEXT UNIQUE,expires INTEGER DEFAULT 0,alert INTEGER DEFAULT 0,mid INTEGER,UNIQUE(uid,mid));
CREATE TABLE IF NOT EXISTS promos(code TEXT PRIMARY KEY,discount INTEGER);
CREATE TABLE IF NOT EXISTS prices(idx INTEGER PRIMARY KEY,stars INTEGER);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v INTEGER);
""")
def api(method,**kw):
    req=urllib.request.Request('https://api.telegram.org/bot'+TOKEN+'/'+method,json.dumps(kw).encode(),{'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=40) as f:
        return json.load(f)['result']
def send(uid,text,**kw):
    return api('sendMessage',chat_id=uid,text=text,**kw)
def one(sql,*args):
    return db.execute(sql,args).fetchone()
def setting(key):
    r=one('select v from settings where k=?',key)
    return r[0] if r else 0
def setval(key,val):
    with db: db.execute('insert or replace into settings values(?,?)',(key,val))
def summary(o):
    return f"№{o['id']} · {o['items']} · {o['rub']} ₽"+(f" · {o['stars']} ⭐ за {o['days']} дн." if o['stars'] else '')+" · "+o['status']+(time.strftime(" до %d.%m.%Y",time.gmtime(o['expires'])) if o['expires'] else '')
def quote(uid,items):
    if type(items)!=list or not 1<=len(items)<=4 or any(type(i)!=int or not 0<=i<4 for i in items) or len(set(items))!=len(items):
        raise ValueError()
    discount=one('select discount from clients join promos on promo=code where uid=?',uid)
    pct=100-(discount[0] if discount else 0)
    rates=[one('select stars from prices where idx=?',i) for i in items]
    stars=max(1,sum(r[0] for r in rates)*pct//100) if all(rates) and setting('days') else 0
    return ', '.join(NAMES[i] for i in items),sum(RUB[i] for i in items)*pct//100,stars,setting('days')
def valid(uid,p):
    o=one('select * from orders where id=? and uid=?',(p.get('invoice_payload') or '').removeprefix('intelix-'),uid)
    if o and o['status']=='заявка' and o['stars']>0 and p.get('currency')=='XTR' and p.get('total_amount')==o['stars']:
        return o
def handle(u):
    if 'pre_checkout_query' in u:
        q=u['pre_checkout_query']
        ok=bool(valid(q['from']['id'],q))
        return api('answerPreCheckoutQuery',pre_checkout_query_id=q['id'],ok=ok,**({} if ok else {'error_message':'Проверьте заказ или напишите '+CONTACT}))
    m=u.get('message',{})
    if m.get('chat',{}).get('type')!='private':return
    uid=m['chat']['id']
    parts=m.get('text','').split()
    cmd,*args=parts or ['']
    ref=int(args[0]) if cmd=='/start' and args and args[0].isdigit() and len(args[0])<17 else 0
    with db: db.execute('insert or ignore into clients(uid,ref) values(?,?)',(uid,ref if ref!=uid and one('select uid from clients where uid=?',ref) else 0))
    if 'successful_payment' in m:
        p=m['successful_payment']
        charge=p['telegram_payment_charge_id']
        if one('select id from orders where charge=?',charge):return
        o=valid(uid,p)
        if not o:
            return send(ADMIN,f'Проверить платёж клиента {uid}, идентификатор {charge}')
        with db: db.execute("update orders set status='оплачен',charge=? where id=?",(charge,o['id']))
        send(uid,f"Оплата заказа №{o['id']} получена. Подключение вручную через {CONTACT}.")
        return send(ADMIN,f"Оплачен №{o['id']} · {uid} · {o['items']}\nПосле подключения /activate {o['id']} {o['days']}")
    if 'web_app_data' in m:
        try: q=quote(uid,json.loads(m['web_app_data']['data'])['items'])
        except (ValueError,TypeError,KeyError):return send(uid,'Откройте магазин заново через /start.')
        with db:
            c=db.execute("insert or ignore into orders(uid,items,rub,stars,days,status,mid) values(?,?,?,?,?,'заявка',?)",(uid,*q,m['message_id']))
        if not c.rowcount:return
        o=one('select * from orders where id=?',c.lastrowid)
        send(uid,summary(o)+'\nУсловия и подключение — '+CONTACT+('. Для оплаты после согласования условий отправьте /pay '+str(o['id']) if o['stars'] else ''))
        return send(ADMIN,summary(o)+f"\nКлиент {uid} · "+('@'+m['from']['username'] if m['from'].get('username') else 'без username'))
    if cmd=='/pay' and args:
        o=one("select * from orders where uid=? and id=? and status='заявка'",uid,args[0])
        if o and o['stars']:
            return api('sendInvoice',chat_id=uid,title='Intelix №'+str(o['id']),description=o['items']+f" · {o['days']} дн. · ручное подключение через "+CONTACT,payload='intelix-'+str(o['id']),currency='XTR',provider_token='',prices=[{'label':'Подписки','amount':o['stars']}])
        return send(uid,'Счёт недоступен. Поддержка '+CONTACT)
    if cmd in ('/profile','Мои'):
        n=one('select count(*) from clients where ref=?',uid)[0]
        orders=db.execute('select * from orders where uid=? order by id desc limit 10',(uid,))
        return send(uid,f'Ваш ID {uid} · приглашено {n}\nhttps://t.me/{BOT}?start={uid}\n'+('\n'.join(map(summary,orders)) or 'Заказов пока нет.'))
    if cmd=='/promo' and args:
        code=args[0].upper()
        r=one('select discount from promos where code=?',code)
        if not r:return send(uid,'Код не найден.')
        with db:db.execute('update clients set promo=? where uid=?',(code,uid))
        return send(uid,f'Скидка {r[0]}% появится в заявке после отправки корзины.')
    if uid==ADMIN:
        if cmd=='/admin':
            return send(uid,'/orders — заявки\n/rates 1 2 3 4 30 — цены ⭐ по порядку ChatGPT, Claude, Grok, Gemini и срок в днях. Замените все числа.\n/code КОД процент\n/activate номер дни\n/refund номер')
        if cmd=='/orders':
            return send(uid,'\n'.join(str(o['uid'])+' · '+summary(o) for o in db.execute('select * from orders order by id desc limit 20')) or 'Нет заявок')
        if cmd=='/rates' and len(args)==5 and all(a.isdigit() and 0<int(a)<=10000 for a in args):
            with db:
                db.executemany('insert or replace into prices values(?,?)',enumerate(map(int,args[:4])))
                db.execute("insert or replace into settings values('days',?)",(int(args[4]),))
            return send(uid,'Цены и срок обновлены для новых заявок.')
        if cmd=='/code' and len(args)==2 and args[1].isdigit() and 0<int(args[1])<100:
            with db:db.execute('insert or replace into promos values(?,?)',(args[0].upper(),int(args[1])))
            return send(uid,'Промокод сохранён.')
        if cmd in ('/activate','/refund') and args:
            o=one('select * from orders where id=?',args[0])
            if not o:return send(uid,'Заказ не найден.')
            if cmd=='/refund' and o['charge'] and o['status']!='возврат':
                api('refundStarPayment',user_id=o['uid'],telegram_payment_charge_id=o['charge'])
                with db:db.execute("update orders set status='возврат',expires=0 where id=?",(o['id'],))
                return send(o['uid'],'Возврат по заказу №'+args[0]+' оформлен.')
            if cmd=='/activate' and len(args)==2 and args[1].isdigit() and 0<int(args[1])<=3650 and (o['status']=='оплачен' or (not o['stars'] and o['status']=='заявка')):
                days=o['days'] if o['stars'] else int(args[1])
                with db:db.execute("update orders set status='активен',expires=? where id=?",(int(time.time())+days*86400,o['id']))
                return send(o['uid'],f"Заказ №{o['id']} активирован на {days} дн.")
            return send(uid,'Проверьте статус и параметры заказа.')
    if cmd in ('/support','/paysupport','Поддержка'):return send(uid,'По заказам и возвратам пишите '+CONTACT+' и укажите номер заказа.')
    text=m.get('text','').lower()
    if any(w in text for w in ('возврат','не работает','проблем','ошиб','оператор','поддерж','менеджер')):
        return send(uid,'Напишите '+CONTACT+' и укажите номер заказа, если он есть. Не отправляйте пароль и коды входа.')
    if any(w in text for w in ('купить','заказать','оплат','оформить','подключить')):
        return send(uid,'Отправьте /start и нажмите «Открыть Intelix» на клавиатуре бота. Добавьте подписку в корзину и отправьте заявку. До оплаты уточните тариф и срок у '+CONTACT+'.')
    if any(w in text for w in ('срок','лимит','месяц','продли')):
        return send(uid,'Срок и лимиты зависят от тарифа. Уточните их у '+CONTACT+'. Срок активированной подписки можно посмотреть в /profile.')
    if any(w in text for w in ('цен','прайс','стоит','стоим','сколько','подпис','тариф','gpt','гпт','claude','клод','grok','грок','gemini','джемини')):
        return send(uid,'Подписки Intelix\n'+'\n'.join(f'{name} — {price} ₽' for name,price in zip(NAMES,RUB))+'\nОткрыть магазин — /start. Вопросы — '+CONTACT)
    return send(uid,'Intelix · Подписки на ИИ\nВыберите нейросеть в магазине.\n/profile — заказы и приглашения\n/promo КОД — скидка\nПоддержка '+CONTACT,reply_markup={'resize_keyboard':True,'keyboard':[[{'text':'Открыть Intelix','web_app':{'url':URL}}],['Мои заказы','Поддержка']]})
def alerts():
    now=int(time.time())
    for o in db.execute("select * from orders where status='активен' and expires<=?",(now+259200,)).fetchall():
        if o['expires']<=now:
            with db:db.execute("update orders set status='истёк' where id=?",(o['id'],))
        elif not o['alert']:
            try:send(o['uid'],summary(o)+'\nСрок скоро закончится. Продление — '+CONTACT)
            except Exception:continue
            with db:db.execute('update orders set alert=1 where id=?',(o['id'],))
if __name__=='__main__':
    if not TOKEN or not ADMIN:raise SystemExit('Задайте BOT_TOKEN и ADMIN_ID')
    BOT=api('getMe')['username']
    last=0
    while True:
        try:
            if time.time()-last>3600:alerts();last=time.time()
            for u in api('getUpdates',offset=setting('offset'),timeout=20,allowed_updates=['message','pre_checkout_query']):
                try:handle(u)
                except Exception as e:logging.error('Update %s: %s',u['update_id'],type(e).__name__)
                setval('offset',u['update_id']+1)
        except Exception as e:
            logging.error(type(e).__name__)
            time.sleep(5)
