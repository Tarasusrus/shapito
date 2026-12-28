"""The agents write to each other in English: it takes fewer tokens. Only what the owner reads is in the language of the owner."""
import re
def english(text):
    """Quoted words, names in backticks and code may be in any language: a product speaks the language of its users."""
    t = re.sub(r'(?s)```.*?```|`[^`\n]*`|«[^»]*»|"[^"\n]*"|“[^”]*”|(?<!\w)\'[^\'\n]*\'(?!\w)|(?m:^[ \t]*>[^\n]*)', ' ', text); a = len(re.findall('[A-Za-z]', t)); c = len(re.findall('[А-Яа-яЁё]', t))
    return c <= 0.15 * (a + c)
def told(owner):
    return '# Language\n\nWrite everything in English, briefly: the other agents read it. Words the product shows to its users stay in their language, in quotes; comments in the code follow the project. ' + (f'Only this is for the owner and in Russian, plain words, no names of files or functions, addressing them as «ты»: {owner}.' if owner else 'Nothing you write here is read by the owner.')
