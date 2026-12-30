"""Read each sentence as a whole, using the same token IDs as the dictionary units."""

INSTRUCTIONS = """
For every sentence also supply one analysis, in order, keyed by its first token ID.
Use English for the teaching text. In label give a short plain paraphrase of the whole
message, preserving questions, negation, uncertainty and who did what. In explanation
connect the parts in one or two learner-friendly sentences. Explain what the word order,
clause links or timing tell us here. Point to the original words in quotes. Explain how
the parts work together, without listing individual definitions or inventing context.
For a fragment identify its function without inventing a subject or a complete event.
Map the main grammatical groups using short role labels such as Subject, Verb, Object,
Time or Reported clause. Select a few useful chunks, in order of first appearance.
For complex sentences group by clause where helpful. Include modifiers with their
phrase. Use only the numbered tokens of this sentence, with no overlap between groups.
Keep separated verb parts together even with an object between them. For example,
in 'She turned the job down' use Subject [1], Verb [2,5], Object [3,4].
"""


def _short(value, maximum):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= maximum:
        raise ValueError("Give concise, nonempty sentence and role descriptions.")
    return value.strip()


def read(analyses, sentences, tokens):
    if not isinstance(analyses, list) or len(analyses) != len(sentences):
        raise ValueError("Supply one analysis for each sentence, in order.")
    results = {}
    for analysis, sentence in zip(analyses, sentences, strict=True):
        first, surface = sentence["tokens"][0]
        if type(analysis["first"]) is not int or analysis["first"] != first:
            raise ValueError("Identify the sentence by its first token ID.")
        text = sentence["text"]
        start = tokens[first - 1][1] - text.index(surface)
        available = {i for i, _ in sentence["tokens"]}
        groups = []
        if not isinstance(analysis["groups"], list) or not analysis["groups"]:
            raise ValueError("Name the main parts of this sentence.")
        for group in analysis["groups"]:
            parts = group["parts"]
            if (
                not isinstance(parts, list)
                or not parts
                or any(type(i) is not int or i not in available for i in parts)
                or parts != sorted(set(parts))
            ):
                raise ValueError(
                    "Use distinct ordered token IDs in the same sentence for each group."
                )
            available.difference_update(parts)
            # Keep the learner's spelling, spacing and punctuation. Never ask the model
            # to copy text or calculate character offsets.
            spans = []
            previous = None
            for i in parts:
                _, a, b = tokens[i - 1]
                if previous is not None and i == previous + 1:
                    spans[-1][1] = b - start
                else:
                    spans.append([a - start, b - start])
                previous = i
            groups.append(
                {
                    "label": _short(group["label"], 70),
                    "text": " … ".join(text[a:b] for a, b in spans),
                    "parts": spans,
                }
            )
        results[first] = {
            "label": _short(analysis["label"], 220),
            "explanation": _short(analysis["explanation"], 550),
            "groups": sorted(groups, key=lambda g: g["parts"][0][0]),
        }
    return results
