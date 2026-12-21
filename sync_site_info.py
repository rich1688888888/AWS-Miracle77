"""Render shared project facts into every page before packaging the website."""
import html
import json
import re
from pathlib import Path

ROOT=Path(__file__).resolve().parent
PAGES=('index.html','map.html','analytics.html','architecture.html','poc.html','budget.html','log.html','admin.html','feedback.html')


def block(name,body):
    return f'<!-- SYNC:{name}:START -->\n{body}\n<!-- SYNC:{name}:END -->'


def replace_block(text,name,body):
    pattern=rf'<!-- SYNC:{name}:START -->.*?<!-- SYNC:{name}:END -->'
    if len(re.findall(pattern,text,re.S))!=1:raise ValueError('Missing or duplicate shared section: '+name)
    return re.sub(pattern,lambda _:block(name,body),text,flags=re.S)


def table(headers,rows):
    e=html.escape
    return '<div class="site-info-table"><table><thead><tr>'+''.join('<th>'+e(x)+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+e(str(c))+'</td>' for c in r)+'</tr>' for r in rows)+'</tbody></table></div>'


def main():
    data=json.loads((ROOT/'assets/site-info.json').read_text(encoding='utf-8'))
    e=html.escape
    banner=f'<aside class="site-sync-note">網站資訊更新：{e(data["updated_at"])}　·　<a href="log.html#week-current">本週工作紀錄</a>　·　<a href="poc.html#current-status">功能狀態與限制</a></aside>'
    weekly=f'<section id="week-current" class="card site-info-week"><h2>{e(data["week"])}｜功能擴充與資訊同步</h2><ul>'+''.join(f'<li><strong>{e(title)}：</strong>{e(detail)}</li>' for title,detail in data['completed'])+'</ul></section>'
    updates=data.get('work_log_updates',[])
    if updates:
        weekly=weekly.replace('id="week-current"','id="week-20261026"')
        entries=[]
        for index,entry in enumerate(sorted(updates,key=lambda row:row['date'],reverse=True)):
            section_id='week-current' if index==0 else 'work-'+entry['date']
            entries.append(f'<section id="{e(section_id)}" class="card site-info-week"><h2>{e(entry["date"])}｜{e(entry["title"])}</h2><ul>'+''.join(f'<li><strong>{e(title)}：</strong>{e(detail)}</li>' for title,detail in entry['items'])+'</ul></section>')
        weekly='\n'.join(entries)+'\n'+weekly
    status='<section id="current-status" class="card"><h2>目前限制與待完成事項</h2><ul>'+''.join('<li>'+e(x)+'</li>' for x in data['limitations'])+'</ul><p><a href="analytics.html#coverage-panel">查看最新縣市完整度與來源狀態</a></p></section>'
    tests='<section class="card"><h2>本版驗證紀錄</h2>'+table(['項目','驗證依據與結果','狀態'],data['verification'])+'</section>'
    services=table(['元件','資源／服務','實際職責','用量與範圍'],data['services'])
    costs=table(['服務／元件','資源','計費與用量控制'],[(r[0],r[1],r[3]) for r in data['services']])
    team=data.get('team')
    team_section=''
    if team:
        team_section='<section id="team-work" class="card"><h2>團隊成員介紹與分工</h2><p>'+e(team['intro'])+'</p>'+table(['組員／學號','主要職責','工作內容'],team['roles'])
        team_section+='<p>'+e(team['withdrawal'])+'</p><h3>Token 使用與工具切換</h3><p>'+e(team['ai_usage'])+'</p>'
        if team.get('usage_rows'):
            team_section+=table(['工具','統計範圍','非快取輸入','快取輸入','輸出含推理','合計含快取'],team['usage_rows'])+'<p class="member-caption">'+e(team['usage_notes'])+'</p>'
        team_section+='</section>'
    for name in PAGES:
        path=ROOT/name;text=path.read_text(encoding='utf-8')
        if '<!-- SYNC:banner:START -->' not in text:
            marker=re.search(r'<(?:main|div)\b[^>]*class="[^"]*\bmain-content\b[^"]*"[^>]*>',text)
            if not marker:raise ValueError('Missing main content: '+name)
            text=text[:marker.end()]+'\n'+block('banner',banner)+text[marker.end():]
        else:text=replace_block(text,'banner',banner)
        if name in ('poc.html','log.html'):
            text=re.sub(r'<!-- SYNC:team:START -->.*?<!-- SYNC:team:END -->\s*','',text,flags=re.S)
        if team and name=='index.html':
            if '<!-- SYNC:team:START -->' in text:text=replace_block(text,'team',team_section)
            else:
                end=text.index('<!-- SYNC:banner:END -->')+len('<!-- SYNC:banner:END -->')
                if name=='index.html':end=text.index('</header>',end)+len('</header>')
                text=text[:end]+'\n'+block('team',team_section)+text[end:]
        if name=='log.html':text=replace_block(text,'week',weekly)
        if name=='poc.html':
            text=re.sub(r'<!-- SYNC:week:START -->.*?<!-- SYNC:week:END -->\s*','',text,flags=re.S)
            text=replace_block(text,'status',status)
            text=replace_block(text,'tests',tests)
        if name=='architecture.html':text=replace_block(text,'services',services)
        if name=='budget.html':
            text=replace_block(text,'services',costs)
            text=replace_block(text,'budget-week','<section id="week-current" class="card"><h2>預算更新與進度</h2><p>本頁呈現成本來源、用量控制與實際帳務明細；每週工作及新增服務紀錄請見<a href="log.html#week-current">本週工作紀錄</a>。</p></section>')
        path.write_text(text,encoding='utf-8')
    architecture=ROOT/'architecture.html'
    content=architecture.read_text(encoding='utf-8')
    content=re.sub(r'依目前部署實作繪製 · \d{4} / \d{2} / \d{2}',
                   '依目前部署實作繪製 · '+data['updated_at'].replace('-',' / '),content)
    architecture.write_text(content,encoding='utf-8')
    diagram=ROOT/'assets/cloud-architecture.svg'
    content=diagram.read_text(encoding='utf-8')
    content=re.sub(r'奇蹟77 · \d{4}\.\d{2}\.\d{2}',
                   '奇蹟77 · '+data['updated_at'].replace('-','.'),content)
    diagram.write_text(content,encoding='utf-8')
    print(f'Synchronized shared project information across {len(PAGES)} pages.')


if __name__=='__main__':main()
