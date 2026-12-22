import re
from datetime import datetime
from typing import Any

import contentful
from contentful.resource import FieldsResource, Resource

from server.config import (
    CONTENTFUL_ACCESS_TOKEN,
    CONTENTFUL_CONTENT_TYPE_ID,
    CONTENTFUL_SPACE_ID,
)

_client: Any | None = None


def _get_client() -> Any | None:
    """Returns the Contentful client, creating it on first use.

    Constructing the client fetches the space's content types over the network, so it is
    deferred until a blog endpoint needs it. A failed attempt is not cached, so the next
    request tries again.
    """
    global _client
    if _client is None:
        try:
            _client = contentful.Client(CONTENTFUL_SPACE_ID, CONTENTFUL_ACCESS_TOKEN)
        except Exception as e:
            print(f"Failed to initialise Contentful client: {e}")
    return _client


def normalise_contentful_data(data: Any) -> Any:
    """Recursively converts Contentful SDK objects (Entries, Assets, Links, datetimes)
    into JSON-serialisable dictionaries and strings.
    """
    if isinstance(data, list):
        return [normalise_contentful_data(item) for item in data]

    if isinstance(data, dict):
        return {k: normalise_contentful_data(v) for k, v in data.items()}

    if isinstance(data, FieldsResource):
        return {
            "sys": normalise_contentful_data(data.sys),
            "fields": normalise_contentful_data(data.fields()),
        }

    if isinstance(data, Resource):
        return {"sys": normalise_contentful_data(data.sys)}

    if isinstance(data, datetime):
        return data.isoformat()

    return data


def extract_first_image(content: Any) -> str | None:
    """Traverses content (Rich Text or Markdown string) to find the first image URL."""
    if not content:
        return None

    if isinstance(content, str):
        match = re.search(r"!\[[^\]]*\]\(([^)]*)\)", content)
        if match:
            url = match.group(1)
            if url.startswith("//"):
                return f"https:{url}"
            return url
        return None

    if isinstance(content, dict):
        if content.get("nodeType") == "embedded-asset-block":
            try:
                data_dict = content.get("data", {})
                target = data_dict.get("target", {})

                if isinstance(target, dict):
                    fields = target.get("fields", {})
                    file_data = fields.get("file", {})

                    asset_url: str | None = (
                        file_data.get("url")
                        if isinstance(file_data.get("url"), str)
                        else None
                    )

                    if asset_url:
                        if asset_url.startswith("//"):
                            return f"https:{asset_url}"
                        return asset_url
            except (AttributeError, KeyError, TypeError):
                pass

        content_list = content.get("content", [])
        if isinstance(content_list, list):
            for node in content_list:
                url = extract_first_image(node)
                if url:
                    return url

    return None


def get_all_posts() -> list[dict[str, Any]] | None:
    """Fetches all blog post entries from Contentful."""
    client = _get_client()
    if not client:
        return None
    try:
        entries: list[Any] = client.entries(
            {
                "content_type": CONTENTFUL_CONTENT_TYPE_ID,
                "order": "-sys.createdAt",
            }
        )

        posts: list[dict[str, Any]] = []
        for entry in entries:
            fields = entry.fields()

            raw_content = fields.get("content")
            normalised_content = normalise_contentful_data(raw_content)
            thumbnail_url = extract_first_image(normalised_content)

            posts.append(
                {
                    "id": entry.id,
                    "title": fields.get("title"),
                    "slug": fields.get("slug"),
                    "summary": fields.get("summary"),
                    "thumbnail": thumbnail_url,
                    "published_date": normalise_contentful_data(
                        entry.sys.get("created_at")
                    ),
                }
            )

        return posts
    except Exception as e:
        print(f"Error fetching posts from Contentful: {e}")
        return None


def get_post_by_slug(slug: str) -> dict[str, Any] | None:
    """Fetches a single blog post entry by its slug from Contentful."""
    client = _get_client()
    if not client:
        return None
    try:
        entries: list[Any] = client.entries(
            {
                "content_type": CONTENTFUL_CONTENT_TYPE_ID,
                "fields.slug": slug,
                "limit": 1,
            }
        )
        if not entries:
            return None

        entry = entries[0]

        fields = entry.fields()

        return {
            "id": entry.id,
            "title": fields.get("title"),
            "slug": fields.get("slug"),
            "content": normalise_contentful_data(fields.get("content")),
            "published_date": normalise_contentful_data(entry.sys.get("created_at")),
        }
    except Exception as e:
        print(f"Error fetching post '{slug}' from Contentful: {e}")
        return None
