import os
import sys
import json
import base64
import requests
import yaml

USER = "GoogleHub67"
OUT_PATH = "_data/repos.yml"
CATS = ["chess", "game", "sys", "ops", "utils", "lang", "app", "web", "db", "infra", "dflt"]
HEADERS = {
    "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
    "Accept": "application/vnd.github+json",
}
FORCE_REGEN = "--force" in sys.argv


def get_all_repos():
    repos = []
    page = 1
    while True:
        url = f"https://api.github.com/users/{USER}/repos?per_page=100&page={page}&sort=updated"
        r = requests.get(url, headers=HEADERS, timeout=30)
        r.raise_for_status()
        batch = r.json()
        if not batch:
            break
        repos.extend(batch)
        page += 1
    return repos


def get_readme(repo_name):
    r = requests.get(f"https://api.github.com/repos/{USER}/{repo_name}/readme", headers=HEADERS, timeout=30)
    if r.status_code != 200:
        return ""
    raw = base64.b64decode(r.json().get("content", "")).decode("utf-8", errors="ignore")
    return raw[:2500]


def ask_qwen(name, lang, short_desc, readme):
    prompt = f"""Classify and describe this GitHub project in a single crisp, technical portfolio sentence.
STRICT RULE: The "desc" field MUST be between 15 and 20 words long. Count your words carefully before responding.
Allowed categories: {', '.join(CATS)}
Repo: {name} | Language: {lang} | GitHub blurb: {short_desc}
README excerpt:
{readme}

Respond ONLY in valid JSON: {{"desc": "...", "cat": "..."}}"""

    for attempt in range(2):
        res = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "qwen2.5:3b",
                "prompt": prompt,
                "format": "json",
                "stream": False,
            },
            timeout=90,
        )
        res.raise_for_status()
        data = json.loads(res.json()["response"])
        cat = str(data.get("cat", "dflt")).strip().lower()
        desc = str(data.get("desc", short_desc)).strip()
        word_count = len(desc.split())

        if 15 <= word_count <= 20:
            return desc, (cat if cat in CATS else "dflt")

        # Nudge Qwen on retry if word count missed the 15-20 range
        prompt += f"\nPrevious draft had {word_count} words. Adjust it to be strictly 15 to 20 words."

    return (desc if desc else short_desc), (cat if cat in CATS else "dflt")

def main():
    existing_map = {}
    if os.path.exists(OUT_PATH):
        with open(OUT_PATH, "r", encoding="utf-8") as f:
            for item in yaml.safe_load(f) or []:
                existing_map[item.get("name", "").strip()] = item

    repos = get_all_repos()
    updated = []

    for repo in repos:
        name = repo["name"]
        short_desc = (repo.get("description") or f"Repository for {name}.").strip()
        api_lang = repo.get("language") or "Markdown"
        url = repo["html_url"]

        old = existing_map.get(name)
        old_desc = str(old.get("desc", "")).strip() if old else ""
        old_cat = str(old.get("cat", "dflt")).strip() if old else "dflt"
        old_lang = old.get("lang", api_lang) if old else api_lang
        if isinstance(old_lang, str):
            old_lang = old_lang.strip()

        # Use Qwen if repo is new, has a short placeholder desc (< 90 chars), or --force is passed
        if FORCE_REGEN or not old or len(old_desc) < 90:
            print(f"🤖 Generating description & category for {name}...")
            readme = get_readme(name)
            try:
                desc, cat = ask_qwen(name, old_lang, short_desc, readme)
            except Exception as e:
                print(f"⚠️ Qwen failed for {name}: {e}")
                desc = old_desc if old_desc else short_desc
                cat = old_cat
        else:
            desc = old_desc
            cat = old_cat

        updated.append({
            "name": name,
            "desc": desc,
            "lang": old_lang if old_lang else api_lang,
            "cat": cat,
            "url": url,
        })

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        for entry in updated:
            f.write(f'- name: "{entry["name"]}"\n')
            safe_desc = entry["desc"].replace('"', '\\"').replace("\n", " ")
            f.write(f'  desc: "{safe_desc}"\n')
            if isinstance(entry["lang"], list):
                langs_str = ", ".join(f'"{l.strip()}"' for l in entry["lang"])
                f.write(f'  lang: [{langs_str}]\n')
            else:
                f.write(f'  lang: "{entry["lang"]}"\n')
            f.write(f'  cat: "{entry["cat"]}"\n')
            f.write(f'  url: "{entry["url"]}"\n\n')


if __name__ == "__main__":
    main()
