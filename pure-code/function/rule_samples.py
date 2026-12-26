"""试跑窗口按语言给出可替换的短例子，所有内容均为合成数据。"""

SAMPLES = {
    "HTML": '<!-- note -->\n<p title="demo">Hello</p>\n<script>let a = 2; // note\n</script>',
    "XML": '<!-- note -->\n<text><![CDATA[<!-- data -->]]></text>',
    "Vue": '<template><!-- note --><p>{{ name }}</p></template>\n<script setup lang="ts">\n'
           'const name = "Demo"; // note\n</script>',
    "Kotlin": 'val url = """https://example.org""" // note\nprintln(url)',
    "Swift": 'let name = #"quoted " // value"# // note\nprint(name)',
    "Dart": r"final url = r'https://example.org'; // note",
    "Scala": 'val name = """// data""" // note\nprintln(name)',
    "SQL": "SELECT $tag$-- value$tag$ AS sample; -- note",
    "Lua": "local name = [=[-- value]=] -- note\nprint(name)",
    "Shell": '#!/bin/sh\nname="demo"\necho ${#name} # note',
    "PowerShell": '$tag = "# value" # note\nWrite-Output $tag',
    "PHP": "<?php\n$url = 'https://example.org'; // note\necho $url;",
    "Ruby": 'message = %q{# value} # note\nputs message',
    "CSS": 'a::after { content: "/* value */"; } /* note */',
    "SCSS": '.logo { background: url(https://example.org/icon.svg); } // note',
    "JSONC": '{\n  "url": "https://example.org" // note\n}',
}
