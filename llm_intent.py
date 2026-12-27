import os
import re
import json
import anthropic
from dotenv import load_dotenv


# ============================================================
# LOAD ENVIRONMENT VARIABLES
# ============================================================

load_dotenv()

api_key = os.getenv("ANTHROPIC_API_KEY")


# ============================================================
# CREATE CLAUDE CLIENT
# ============================================================

client = None

if api_key:
    client = anthropic.Anthropic(api_key=api_key)


_BUDGET_PATTERN = re.compile(
    r"(?:under|below|within|less\s+than|up\s*to|upto|not\s+more\s+than|budget(?:\s+of)?|maximum|max|<=)"
    r"\s*(?:₹|rs\.?|inr)?\s*"
    r"(\d+(?:,\d+)?)"
    r"(\s*k\b)?"
)


def _has_any_word(text, words):
    """Match whole words/phrases so substrings like 'table' do not match 'tablet'."""
    return any(re.search(rf"\b{re.escape(word)}\b", text) for word in words)


# ============================================================
# RULE-BASED FALLBACK
# ============================================================

def fallback_parse_intent(user_text):
    """
    Extract shopping intent without using an LLM.

    This works as a fallback when Claude is unavailable
    or there are no API credits.
    """

    text = user_text.lower().strip()

    # --------------------------------------------------------
    # FIND BUDGET
    # --------------------------------------------------------

    max_price = None

    price_match = _BUDGET_PATTERN.search(text)

    if price_match:

        price_text = price_match.group(1).replace(",", "")

        max_price = int(price_text)

        # Handle values such as "3k"
        if price_match.group(2):
            max_price *= 1000

    # --------------------------------------------------------
    # CATEGORY AND TAGS
    # --------------------------------------------------------

    category = None
    tags = []

    # ========================================================
    # SHOES
    # ========================================================

    if _has_any_word(text, [
        "shoe",
        "shoes",
        "sneaker",
        "sneakers",
        "running"
    ]):

        category = "shoes"

        if _has_any_word(text, ["running"]):
            tags.append("running")

        if _has_any_word(text, ["sneaker", "sneakers"]):
            tags.append("sneakers")

        if _has_any_word(text, ["casual"]):
            tags.append("casual")

        if _has_any_word(text, ["formal"]):
            tags.append("formal")

        if _has_any_word(text, ["sports", "sport"]):
            tags.append("sports")

    # ========================================================
    # ELECTRONICS
    # ========================================================

    elif _has_any_word(text, [
        "headphone",
        "headphones",
        "earphone",
        "earphones",
        "earbud",
        "earbuds",
        "phone",
        "smartphone",
        "laptop",
        "tablet",
        "electronics"
    ]):

        category = "electronics"

        if _has_any_word(text, ["headphone", "headphones"]):
            tags.append("headphones")

        if _has_any_word(text, ["earphone", "earphones"]):
            tags.append("earphones")

        if _has_any_word(text, ["earbud", "earbuds"]):
            tags.append("earbuds")

        if _has_any_word(text, ["phone", "smartphone"]):
            tags.append("smartphone")

        if _has_any_word(text, ["laptop"]):
            tags.append("laptop")

        if _has_any_word(text, ["tablet"]):
            tags.append("tablet")

        if _has_any_word(text, ["wireless"]):
            tags.append("wireless")

        if _has_any_word(text, ["gaming"]):
            tags.append("gaming")

    # ========================================================
    # FURNITURE
    # ========================================================

    elif _has_any_word(text, [
        "sofa",
        "furniture",
        "chair",
        "table",
        "bed"
    ]):

        category = "furniture"

        if _has_any_word(text, ["sofa"]):
            tags.append("sofa")

        if _has_any_word(text, ["chair"]):
            tags.append("chair")

        if _has_any_word(text, ["table"]):
            tags.append("table")

        if _has_any_word(text, ["bed"]):
            tags.append("bed")

    # ========================================================
    # CLOTHING
    # ========================================================

    elif _has_any_word(text, [
        "shirt",
        "tshirt",
        "t-shirt",
        "jeans",
        "dress",
        "jacket",
        "hoodie",
        "clothes",
        "clothing"
    ]):

        category = "clothing"

        if _has_any_word(text, ["shirt"]):
            tags.append("shirt")

        if _has_any_word(text, ["tshirt", "t-shirt"]):
            tags.append("tshirt")

        if _has_any_word(text, ["jeans"]):
            tags.append("jeans")

        if _has_any_word(text, ["dress"]):
            tags.append("dress")

        if _has_any_word(text, ["jacket"]):
            tags.append("jacket")

        if _has_any_word(text, ["hoodie"]):
            tags.append("hoodie")

    # ========================================================
    # BEAUTY
    # ========================================================

    elif _has_any_word(text, [
        "makeup",
        "lipstick",
        "foundation",
        "mascara",
        "skincare",
        "moisturizer",
        "serum",
        "sunscreen",
        "beauty"
    ]):

        category = "beauty"

        if _has_any_word(text, ["lipstick"]):
            tags.append("lipstick")

        if _has_any_word(text, ["foundation"]):
            tags.append("foundation")

        if _has_any_word(text, ["mascara"]):
            tags.append("mascara")

        if _has_any_word(text, ["moisturizer"]):
            tags.append("moisturizer")

        if _has_any_word(text, ["serum"]):
            tags.append("serum")

        if _has_any_word(text, ["sunscreen"]):
            tags.append("sunscreen")

    # ========================================================
    # BAGS
    # ========================================================

    elif _has_any_word(text, [
        "bag",
        "handbag",
        "backpack",
        "purse"
    ]):

        category = "bags"

        if _has_any_word(text, ["handbag"]):
            tags.append("handbag")

        if _has_any_word(text, ["backpack"]):
            tags.append("backpack")

        if _has_any_word(text, ["purse"]):
            tags.append("purse")

    # ========================================================
    # GENERIC FALLBACK
    # ========================================================

    else:
        """
        If the product is not in our predefined categories,
        use the user's text as the search query.

        This means the system can still search for products
        that we haven't explicitly programmed.
        """

        category = "general"

    # --------------------------------------------------------
    # REMOVE SHOPPING WORDS FROM GENERIC QUERY
    # --------------------------------------------------------

    search_text = _BUDGET_PATTERN.sub("", text)

    # Remove common conversational phrases
    phrases_to_remove = [
        "i need",
        "i want",
        "i am looking for",
        "i'm looking for",
        "looking for",
        "find me",
        "find",
        "show me",
        "search for",
        "search",
        "please",
        "get me",
        "buy me",
        "can you find",
        "can you get"
    ]

    for phrase in phrases_to_remove:
        search_text = re.sub(rf"\b{re.escape(phrase)}\b", " ", search_text)

    # --------------------------------------------------------
    # BUILD SEARCH QUERY
    # --------------------------------------------------------

    search_query = " ".join(search_text.split())

    if not search_query:
        search_query = category if category != "general" else text

    # --------------------------------------------------------
    # RETURN STRUCTURED INTENT
    # --------------------------------------------------------

    return {
        "category": category,
        "tags": tags,
        "max_price": max_price,
        "search_query": search_query
    }


# ============================================================
# CLAUDE INTENT PARSER
# ============================================================

def parse_with_claude(user_text):
    """
    Uses Claude to understand the user's shopping request.

    Returns a structured intent.
    """

    model_name = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5")

    response = client.messages.create(
        model=model_name,
        max_tokens=300,
        messages=[
            {
                "role": "user",
                "content": f"""
You are a shopping intent parser.

Understand the following user request:

"{user_text}"

Return ONLY valid JSON in this exact format:

{{
    "category": "shoes",
    "tags": ["running"],
    "max_price": 3000,
    "search_query": "running shoes"
}}

Rules:

- category should be a simple product category.
- tags should contain useful product characteristics.
- max_price should be a number.
- If the user does not provide a budget, use null.
- search_query should contain the actual product terms
  that should be sent to a shopping search API.
- Remove conversational phrases such as
  "I need", "I want", "find me", etc.
- Do not include explanations.
"""
            }
        ]
    )

    response_text = response.content[0].text.strip()
    if response_text.startswith("```"):
        response_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", response_text, flags=re.IGNORECASE).strip()

    # Convert Claude's JSON string into a Python dictionary
    return json.loads(response_text)


# ============================================================
# MAIN INTENT PARSER
# ============================================================

def parse_intent(user_text):
    """
    Main intent parser.

    First tries Claude.
    If Claude is unavailable, it automatically
    uses the rule-based fallback.
    """

    # --------------------------------------------------------
    # Try Claude
    # --------------------------------------------------------

    if client:

        try:

            result = parse_with_claude(user_text)

            print("Intent parser: Claude")

            return result

        except Exception:

            print("Claude unavailable.")
            print("Using rule-based fallback.")

    # --------------------------------------------------------
    # Rule-based fallback
    # --------------------------------------------------------

    result = fallback_parse_intent(user_text)

    print("Intent parser: Rule-based")

    return result


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    request = "I need running shoes under 3000"

    print("User request:")
    print(request)

    result = parse_intent(request)

    print("\nParsed intent:")
    print(result)