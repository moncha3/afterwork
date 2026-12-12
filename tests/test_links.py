import unittest

from afterwork.links import references


class ReferencesTests(unittest.TestCase):
    def test_markup_keeps_first_use_order_and_skips_navigation(self):
        page = """
            <a href="../old/draft.html"><img src="cover.png?x=1#top"></a>
            <area href="archive.zip">
            <link href="../theme.css" rel="stylesheet">
            <video poster="poster.jpg"><source src="./clip.mp4"></video>
            <img src="sub/../cover.png">
            <!-- <img src="ghost.png"> -->
            <script src="main.js"></script>
        """
        self.assertEqual(
            references("out/index.HTML", page),
            [
                "out/cover.png",
                "theme.css",
                "out/poster.jpg",
                "out/clip.mp4",
                "out/main.js",
            ],
        )

    def test_srcset_preserves_commas_in_urls_and_skips_data(self):
        page = """
            <img srcset="data:image/png;base64,AAAA 1x, one.png 2x,two.png 3x">
            <source srcset="a,b.jpg, c.jpg 800w, //cdn.example/img.png 1200w">
        """
        self.assertEqual(references("x.htm", page), ["one.png", "two.png", "a,b.jpg", "c.jpg"])

    def test_svg_symbols_and_paint(self):
        svg = """
            <use xlink:href="../parts.svg#handle"/>
            <use href="#internal"/>
            <image href="cover&amp;back.jpg"/>
            <rect fill="url(#pattern)" filter="url(effects.svg#shadow)"/>
            <a xlink:href="old.svg"><text>old</text></a>
        """
        self.assertEqual(
            references("img/art.svg", svg),
            [
                "parts.svg",
                "img/cover&back.jpg",
                "img/effects.svg",
            ],
        )

    def test_inline_styles_and_modules_use_the_html_directory(self):
        page = """
            <style>@import "../theme.css"; body {background: url('bg.png')}</style>
            <div style="mask: url(icons.svg#cutout)"></div>
            <script type="module">
                import "./app.js";
                const poster = new URL("poster.jpg", import.meta.url);
            </script>
            <script type="application/json">{"example":"import './old.js'"}</script>
        """
        self.assertEqual(
            references("pages/index.html", page),
            [
                "theme.css",
                "pages/bg.png",
                "pages/icons.svg",
                "pages/app.js",
                "pages/poster.jpg",
            ],
        )

    def test_css(self):
        sheet = r"""
            /* url(archived.png) */
            @IMPORT /* dark */ 'night.css' screen;
            @import url( ../reset.css );
            @font-face { src: local('My Font'), URL("../my font.woff2?#iefix") }
            div { background-image: url(my\ image.png), url(data:image/png;base64,AAAA);
                  content: "url(fake.png)"; filter: url(#blur); }
        """
        self.assertEqual(
            references("styles/all.css", sheet),
            [
                "styles/night.css",
                "reset.css",
                "my font.woff2",
                "styles/my image.png",
            ],
        )

    def test_css_comment_run_before_import_url(self):
        css = "@import " + "/* note */" * 64 + "url(theme.css)"
        self.assertEqual(references("main.css", css), ["theme.css"])

    def test_invalid_filename_fails_explicitly(self):
        with self.assertRaises(ValueError):
            references("index.html", '<img src="%00.png">')

    def test_backslashes_expose_traversal(self):
        html = r'<img src="..\..\secret.png">'
        self.assertEqual(references("out/page.html", html), ["../secret.png"])

    def test_javascript_and_typescript(self):
        code = """
            import type { A, B } from "./types.ts";
            import /* comment */ '../theme.css';
            import lib from 'library';
            export * as helper from "../helper.mjs";
            const config = import("./options.json", { with: { type: "json" } });
            const part = new URL("model.glb?rev=4#view", import.meta.url);
            new URL(`../img/cover.png`, import.meta.url);
        """
        self.assertEqual(
            references("src/view.ts", code),
            [
                "src/types.ts",
                "theme.css",
                "helper.mjs",
                "src/options.json",
                "src/model.glb",
                "img/cover.png",
            ],
        )

    def test_skip_computed_js_and_examples(self):
        code = """
            // import "lost.js";
            /* import "./old.js"; */
            const demo = "import './old.js'";
            import("./drafts/" + name);
            import(`./drafts/${name}.js`);
            obj.import("./unused.js");
            new URL("x", "https://example.org/");
            new URL("./old" + ext, import.meta.url);
        """
        self.assertEqual(references("main.js", code), [])

    def test_decode_after_removing_query_and_fragment(self):
        page = """
            <img src="%E6%A8%AA%E6%8A%8A%E6%89%8B%20%231.png?size=300#img">
            <img src="./横把手 %231.png">
            <img src="a+b%3Fc%2520.png">
        """
        self.assertEqual(references("index.html", page), ["横把手 #1.png", "a+b?c%20.png"])

    def test_keep_absolute_and_escaping_paths_for_caller(self):
        page = """
            <img src="/local/image.jpg"><img src="../../secret.png">
            <img src="%2e%2e/%2e%2e/%2e%2e/private.svg">
            <a href="../../archive.html">link</a>
        """
        self.assertEqual(
            references("out/index.html", page),
            [
                "/local/image.jpg",
                "../secret.png",
                "../../private.svg",
            ],
        )

    def test_ignore_external_and_empty_references(self):
        page = """
            <img src="https://host/x.png"><script src="//host/y.js"></script>
            <img src="DATA:image/png;base64,A"><img src="blob:abc">
            <img src="#local"><img src="?cache"><img src=""><img src>
        """
        self.assertEqual(references("index.html", page), [])
        self.assertEqual(references("notes.md", '<img src="old.png">'), [])


if __name__ == "__main__":
    unittest.main()
