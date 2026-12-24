import unittest, tempfile, bot, threading, json, hmac
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from unittest.mock import patch

class Test(unittest.TestCase):
    def setUp(self):
        temp=tempfile.NamedTemporaryFile(dir=bot.ROOT,delete=False)
        temp.close()
        self.addCleanup(bot.Path(temp.name).unlink)
        self.enterContext(patch.object(bot,'DB',bot.Path(temp.name)))
        bot.init()
        self.c=bot.db()
        self.addCleanup(self.c.close)
        self.sent=[]
        self.follow=False
        with patch.object(bot,'graph',self.api):
            for a in ['11','22']:
                bot.account(self.c,dict(token=a,word='хочу',media='77',link='https://example.org/'+a))

    def api(self,t,p,b=None):
        if p.startswith('me?'):
            return dict(user_id=t,username='demo'+t)
        if 'subscribed_apps' in p:
            return {'success':True}
        if b is None:
            self.assertEqual(p,'99?fields=is_user_follow_business')
            return {'is_user_follow_business':self.follow}
        self.sent.append((t,b))

    def comment(self,a='11',word='ХОЧУ 🔥',media='77'):
        v={'id':'555','from':{'id':'99'},'media':{'id':media},'text':word}
        return dict(object='instagram',entry=[dict(id=a,changes=[dict(field='comments',value=v)])])

    def run_event(self,data):
        bot.enqueue(self.c,data)
        while bot.step(self.c,self.api):
            pass

    def start(self,a='11',i=1):
        m=dict(sender=dict(id='99'),timestamp=i)
        if i==1:
            m['postback']=dict(mid='p',payload='START')
        else:
            m['message']=dict(mid=str(i),text='Старт')
        self.run_event(dict(object='instagram',entry=[dict(id=a,messaging=[m])]))

    def test_flow(self):
        self.run_event(self.comment())
        self.run_event(self.comment())
        self.assertEqual(len(self.sent),1)
        self.assertEqual(self.sent[0][1]['recipient'],{'comment_id':'555'})
        self.start()
        self.follow=None
        self.start(i=2)
        self.assertEqual(len(self.sent),3)
        self.assertNotIn('example.org',str(self.sent))
        self.follow=True
        self.start(i=3)
        self.start(i=4)
        self.assertEqual(len(self.sent),4)
        self.assertIn('https://example.org/11',self.sent[-1][1]['message']['text'])

    def test_accounts(self):
        self.run_event(self.comment(word='расхочу'))
        self.run_event(self.comment(media='88'))
        self.run_event(self.comment('33'))
        self.assertFalse(self.sent)
        self.run_event(self.comment())
        self.follow=True
        self.start('22')
        self.assertEqual(len(self.sent),1)
        self.run_event(self.comment('22'))
        self.start('22',2)
        self.start()
        self.assertEqual([t for t,b in self.sent],['11','22','22','11'])
        for t,b in self.sent[-2:]:
            self.assertTrue(b['message']['text'].endswith('/'+t))

    def test_http(self):
        self.c.execute("UPDATE config SET secret='test'")
        server=bot.ThreadingHTTPServer(('127.0.0.1',0),bot.Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url='http://127.0.0.1:%d/webhook'%server.server_port
        token=self.c.execute('SELECT verify FROM config').fetchone()[0]
        with urlopen(url+'?hub.mode=subscribe&hub.challenge=123&hub.verify_token='+token) as r:
            self.assertEqual(r.read(),b'123')
        raw=json.dumps(self.comment()).encode()
        with self.assertRaises(HTTPError) as exc:
            urlopen(url,raw)
        self.assertEqual(exc.exception.code,403)
        exc.exception.close()
        sig='sha256='+hmac.digest(b'test',raw,'sha256').hex()
        with urlopen(Request(url,raw,{'X-Hub-Signature-256':sig})) as r:
            self.assertEqual(r.status,200)
        self.assertTrue(bot.step(self.c,self.api))
        self.assertEqual(len(self.sent),1)

if __name__=='__main__':
    unittest.main()
