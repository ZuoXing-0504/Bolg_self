"""Markdown rendering and feeds for published articles."""
from xml.etree import ElementTree as ET
from flask import Response, g, request, url_for
from markdown_it import MarkdownIt
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound


def code(source, lang, attrs):
    if not lang or len(source)>50000:
        return ""
    try:
        lexer = get_lexer_by_name(lang)
    except ClassNotFound:
        return ""
    return highlight(source, lexer, HtmlFormatter(nowrap=True))


markdown = MarkdownIt("commonmark", {"html": False,"breaks": True,"highlight":code}).enable("table")


def article(source):
    tokens = markdown.parse(source)
    links = []
    for index, token in enumerate(tokens):
        if token.type=="heading_open":
            anchor = "section-" + str(len(links)+1)
            token.attrSet("id",anchor)
            links.append((anchor,tokens[index+1].content))
        elif token.children:
            for child in token.children:
                if child.type=="image":
                    child.attrSet("loading","lazy")
    return markdown.renderer.render(tokens,markdown.options,{}), links


def discovery(app):
    def published():
        return g.db.execute("""SELECT id,title,summary,updated_at FROM posts
            WHERE published=true ORDER BY published_at DESC,id DESC""").fetchall()

    @app.get("/robots.txt")
    def robots():
        template = app.jinja_env.get_template("robots.txt")
        rules = template.render(sitemap=url_for("sitemap", _external=True))
        return Response(rules.rstrip()+"\n", mimetype="text/plain")

    @app.get("/sitemap.xml")
    def sitemap():
        root = ET.Element("urlset",xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
        for path in ("","archive","about"):
            ET.SubElement(ET.SubElement(root,"url"),"loc").text = request.url_root+path
        for p in published():
            item = ET.SubElement(root,"url")
            ET.SubElement(item,"loc").text = url_for("article",pid=p["id"],_external=True)
            ET.SubElement(item,"lastmod").text = p["updated_at"][:10]
        return Response(ET.tostring(root,encoding="utf-8"),mimetype="application/xml")

    @app.get("/feed.xml")
    def feed():
        site = g.db.execute("SELECT * FROM site").fetchone()
        root = ET.Element("rss",version="2.0")
        channel = ET.SubElement(root,"channel")
        ET.SubElement(channel,"title").text = site["name"]
        ET.SubElement(channel,"description").text = site["subtitle"]
        ET.SubElement(channel,"link").text = request.url_root
        for p in published()[:30]:
            item = ET.SubElement(channel,"item")
            link = url_for("article",pid=p["id"],_external=True)
            for key,value in [("title",p["title"]),("description",p["summary"]),("link",link),("guid",link)]:
                ET.SubElement(item,key).text = value
        return Response(ET.tostring(root,encoding="utf-8"),mimetype="application/rss+xml")

def social_links(bio):
    """Use short, explicit profile links in the first paragraph of About."""
    links=[]
    for token in markdown.parse((bio or "").split("\n\n",1)[0]):
        children=token.children or []
        for i,t in enumerate(children[:-1]):
            if t.type=="link_open":
                href=t.attrGet("href")
                label=children[i+1].content.strip()
                if t.attrGet("title")=="首页" and href.startswith("https://") and 0<len(label)<=12:
                    links.append((label,href))
    return links[:2]
