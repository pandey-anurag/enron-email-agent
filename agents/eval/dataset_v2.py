"""
Enron email eval — v2: multi-hop questions.

Each question requires the agent to find and cross-reference 2-3 separate emails
to produce a complete answer. Single-email lookup questions from v1 are replaced
with questions that test thread traversal, sender-network reasoning, and
cross-email inference.

Run once to create the dataset in LangSmith:
    PYTHONPATH=. .venv/bin/python -m eval.dataset_v2
"""
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env", override=False)

from langsmith import Client  # noqa: E402

DATASET_NAME = "enron-email-eval-v2"

# email_ids lists the SQLite IDs of ALL emails the agent must consult to answer.
# key_facts are lowercase substrings that MUST appear in a correct agent answer.
EXAMPLES = [
    # ── Multi-hop: 2 emails required ─────────────────────────────────────────
    {
        "question": (
            "In the CFTC Reauthorization email thread, an external lawyer from Sullivan & Cromwell "
            "and Chris Long each sent separate replies to Mark Haedicke. What did the lawyer say "
            "about the CFTC's political influence on Capitol Hill, and what specific issue "
            "(unrelated to energy) did Chris Long say was most likely to defeat the bill?"
        ),
        "email_ids": [
            "a5f9a5af-8a21-4cd0-852f-74b1d2760e3a",  # raislerk lawyer reply
            "40f80dab-3559-40dd-a53e-a9f8874304fe",  # Chris Long reply
        ],
        "key_facts": ["not much clout", "single stock future"],
        "reference_answer": (
            "The lawyer (raislerk@sullcrom.com) said the CFTC has 'not much clout on Capitol Hill.' "
            "Chris Long said the 'single stock future issue' — not energy provisions — would be the "
            "real obstacle to passing the bill."
        ),
    },
    {
        "question": (
            "Li Sun sent Vince Kaminski an email about TRS deals, which Kaminski forwarded to his "
            "personal AOL address. In a separate email about university projects, Kaminski also "
            "mentioned Li Sun by name. Who was the other person Kaminski listed alongside Li Sun "
            "in that second email, and what two universities were the projects for?"
        ),
        "email_ids": [
            "7a18cb9a-1a46-4119-95cb-19330aed0cf5",  # TRS forwarded by Kaminski
            "1cd30d3e-b80b-4a08-8cf9-a1e7adedef8a",  # Tiger Team / Help email
        ],
        "key_facts": ["kenneth parkhill", "wharton", "rice"],
        "reference_answer": (
            "Kaminski paired Li Sun with Kenneth Parkhill in the 'Help with the Tiger Team' email. "
            "The two university projects were for Wharton and Rice — Kaminski noted both schools "
            "received the same project."
        ),
    },
    {
        "question": (
            "On January 12, 2001, Kaminski forwarded two separate emails on the same day. "
            "One was Li Sun's TRS overview, forwarded to his personal AOL account. "
            "What was the subject of the second email he forwarded that day, and which Enron "
            "colleague did he send it to?"
        ),
        "email_ids": [
            "7a18cb9a-1a46-4119-95cb-19330aed0cf5",  # TRS to AOL
            "05d63324-89bc-44d7-8ac2-a9578599ba67",  # energy book to Stinson
        ],
        "key_facts": ["update on energy book", "stinson gibner"],
        "reference_answer": (
            "Kaminski forwarded an 'update on energy book' email (originally from Julie at Lacima "
            "Group) to Stinson Gibner on January 12, 2001."
        ),
    },
    {
        "question": (
            "Pam Castro at Rice University emailed Kaminski listing seven students whose grades "
            "she still needed. Kaminski replied with a separate group of students and a grade. "
            "What grade did Kaminski assign the group that included Neeraj Hingorani and Rishad "
            "Patel, and what phone number did Pam Castro include for follow-up that evening?"
        ),
        "email_ids": [
            "dae6643f-4613-4564-980d-6cc3260c5c92",  # Castro missing grades email
            "289042e1-79c9-4751-9d91-6c3dd1cf6989",  # Kaminski grade A reply
        ],
        "key_facts": ["grade:  a", "713-668-1704"],
        "reference_answer": (
            "Kaminski assigned that group a grade of A. "
            "Pam Castro provided her phone number as 713-668-1704 for evening contact."
        ),
    },
    {
        "question": (
            "In the California Power Issue email chain, Karen Denne sent a short reply to Gavin "
            "Dillingham noting a board connection related to an LA Times article. Dillingham later "
            "sent a separate email to Steven Kean with a financial firm's report. "
            "Who did Karen Denne say was on the LA Times board, and what investment bank's report "
            "did Dillingham send to Kean about Southern California?"
        ),
        "email_ids": [
            "6d02fe59-fb7d-4d49-aa17-e1cd0d17f58a",  # Karen Denne reply
            "32be3e8c-e38a-4ac9-8fac-106be149827f",  # Dillingham Merrill Lynch
        ],
        "key_facts": ["john bryson", "merrill lynch", "sempra"],
        "reference_answer": (
            "Karen Denne said John Bryson was on the board of the LA Times. "
            "Dillingham later sent Steven Kean a Merrill Lynch report about Sempra and rate "
            "uncertainty in Southern California."
        ),
    },
    {
        "question": (
            "Kaminski had two separate email interactions tied to Rice University: one with "
            "Julie from Lacima Group about energy book orders, and one with Pam Castro about "
            "student grades. How many books did Rice University purchase according to Julie's "
            "email, and what did Julie say would happen to any unsold copies?"
        ),
        "email_ids": [
            "bb036173-573a-477c-92d9-b73686a84bbb",  # Julie energy book
            "dae6643f-4613-4564-980d-6cc3260c5c92",  # Castro grades
        ],
        "key_facts": ["25 books", "credit", "unsold"],
        "reference_answer": (
            "Rice University purchased 25 books. Julie said Lacima would credit their account "
            "for any unsold copies, rather than requiring a return."
        ),
    },
    {
        "question": (
            "Two separate EPRM-related emails arrived in Kaminski's inbox from different sources. "
            "Li Sun forwarded a conference presentation given by a specific accounting firm. "
            "Chris Strickland asked Kaminski to review a new EPRM article draft. "
            "What accounting firm gave the presentation Li Sun forwarded, and what company did "
            "Chris Strickland work for?"
        ),
        "email_ids": [
            "f76709ee-7d03-4480-908d-30512dde71b3",  # Li Sun EPRM presentation
            "88355ee5-8067-49a9-8da7-ac82be465eee",  # Strickland EPRM article
        ],
        "key_facts": ["auther anderson", "lacima"],
        "reference_answer": (
            "Li Sun forwarded a presentation by Auther Anderson (Arthur Andersen) given at a "
            "Risk Conference in Houston. Chris Strickland worked for Lacima Group (lacimagroup.com)."
        ),
    },
    {
        "question": (
            "Kaminski made separate scheduling commitments to two different Enron colleagues around "
            "the same period. He informed Rick Buy about a Petronas visit on a specific date. "
            "He told Shelly Jones which Super Saturday recruiting dates he was available for, "
            "mentioning one trip was for a specific university. What date did Petronas want to "
            "visit, and which university was the recruiting trip for?"
        ),
        "email_ids": [
            "03853fcf-295d-4b64-bebf-e9a1dd780e72",  # Petronas meeting
            "f35618e3-015d-4e71-85d6-3162a2d6bf1d",  # Super Saturday
        ],
        "key_facts": ["february 8", "cmu"],
        "reference_answer": (
            "Petronas wanted to visit on Thursday, February 8 at 10 a.m. "
            "The university recruiting trip Kaminski mentioned was at CMU."
        ),
    },
    {
        "question": (
            "In the CFTC Reauthorization thread, both the external Sullivan & Cromwell lawyer "
            "and Chris Long commented on whether Mark Haedicke should visit Washington. "
            "What did the lawyer say about the value of such a visit, and under what condition "
            "did Chris Long say it would be most beneficial to go?"
        ),
        "email_ids": [
            "a5f9a5af-8a21-4cd0-852f-74b1d2760e3a",  # lawyer reply
            "40f80dab-3559-40dd-a53e-a9f8874304fe",  # Chris Long reply
        ],
        "key_facts": ["very helpful", "after congress returns"],
        "reference_answer": (
            "The lawyer said a visit to Washington 'could be very helpful.' "
            "Chris Long said to decide 'after Congress returns,' once they had a better sense of "
            "the bill's movement in the House."
        ),
    },
    {
        "question": (
            "Two different Lacima Group employees corresponded with Kaminski on related but "
            "separate matters. Julie sent him an invoice for energy books on January 11. "
            "Chris Strickland asked Kaminski to review an EPRM article and mentioned a delivery "
            "deadline to a city. How many total books were in Julie's invoice, and by what day "
            "did Strickland need Kaminski's feedback, and to which city did he need to deliver?"
        ),
        "email_ids": [
            "bb036173-573a-477c-92d9-b73686a84bbb",  # Julie energy book invoice
            "88355ee5-8067-49a9-8da7-ac82be465eee",  # Strickland EPRM article
        ],
        "key_facts": ["50 books", "friday", "london"],
        "reference_answer": (
            "Julie's invoice covered 50 books in total. "
            "Chris Strickland needed Kaminski's feedback by Friday so he could deliver to London."
        ),
    },
    # ── Single-email hard extraction ──────────────────────────────────────────
    {
        "question": (
            "In Kaminski's email to Molly Magee about transfers from Dhabol, two people were "
            "transferred under different terms. What was Anshuman's initial transfer arrangement "
            "and its possible extension, and what type of transfer did Sandeep Kohli receive and "
            "when did it take effect?"
        ),
        "email_ids": ["b2825020-cbeb-483a-8480-fc6ff01c14ba"],
        "key_facts": ["6-month", "permanent", "immediately"],
        "reference_answer": (
            "Anshuman was transferred for a 6-month trial period, with a possible extension to "
            "permanent employment if necessary. Sandeep Kohli received a permanent transfer, "
            "effective immediately."
        ),
    },
    {
        "question": (
            "In Kaminski's email to Christie Patrick about his helpers for university projects, "
            "he asked her to invite two people to specific events. What were the exact two events "
            "he wanted Li Sun and Kenneth Parkhill to attend?"
        ),
        "email_ids": ["1cd30d3e-b80b-4a08-8cf9-a1e7adedef8a"],
        "key_facts": ["dinner", "18th", "friday"],
        "reference_answer": (
            "Kaminski asked Christie to invite Li Sun and Kenneth Parkhill to the dinner on the "
            "18th and to the meetings on Friday."
        ),
    },
    {
        "question": (
            "In the Petronas meeting email, Kaminski asked Rick Buy and David Port to arrange a "
            "presentation. He separately planned to contact two other senior Enron people to set "
            "up a courtesy meeting. Who were those two additional people he planned to reach out to?"
        ),
        "email_ids": ["03853fcf-295d-4b64-bebf-e9a1dd780e72"],
        "key_facts": ["jeff shankman", "john nowlan"],
        "reference_answer": (
            "Kaminski planned to contact Jeff Shankman and John Nowlan to arrange a short "
            "courtesy meeting with the Petronas visitors."
        ),
    },
    {
        "question": (
            "Kaminski replied to Julie from Lacima about a weather training course, stating clear "
            "preferences on location and duration. He also mentioned an action he had taken "
            "regarding potential additional attendees. What location did he prefer and why, "
            "and which internal Enron group did he contact about joining the course?"
        ),
        "email_ids": ["c6f9b1ea-15de-41e1-8fce-a17c0b7b213e"],
        "key_facts": ["enron", "hotel", "one day", "weather desk"],
        "reference_answer": (
            "Kaminski preferred the Enron location over the hotel — 'no reason to pay for the "
            "hotel.' He thought one day made more sense than two. He had contacted the weather "
            "desk about including other people at the training course if they got a good discount."
        ),
    },
    {
        "question": (
            "In Chris Long's reply about CFTC Reauthorization, he named the specific issue most "
            "likely to defeat the bill, identified a senator who needed to receive a message from "
            "Ken Lay, and stated when Haedicke's Washington trip would be most valuable. "
            "What issue would bring the bill down, and which senator did Long name?"
        ),
        "email_ids": ["40f80dab-3559-40dd-a53e-a9f8874304fe"],
        "key_facts": ["single stock future", "gramm", "ken lay"],
        "reference_answer": (
            "Chris Long said the 'single stock future issue' — not energy provisions — would "
            "bring the bill down. He named Senator Gramm as the recipient of a 'clear and "
            "well-timed message' from Ken Lay."
        ),
    },
]


def create_dataset() -> None:
    client = Client()

    existing = [d for d in client.list_datasets() if d.name == DATASET_NAME]
    if existing:
        print(f"Dataset '{DATASET_NAME}' already exists — skipping.")
        print(f"  ID:  {existing[0].id}")
        return

    dataset = client.create_dataset(
        DATASET_NAME,
        description=(
            "Enron email eval v2: 15 multi-hop questions requiring the agent to find and "
            "cross-reference 2-3 separate emails. Tests thread traversal, sender-network "
            "reasoning, and cross-email inference — harder than v1's single-email lookups."
        ),
    )

    inputs = [{"question": e["question"]} for e in EXAMPLES]
    outputs = [
        {
            "key_facts": e["key_facts"],
            "email_ids": e["email_ids"],
            "reference_answer": e["reference_answer"],
        }
        for e in EXAMPLES
    ]

    client.create_examples(inputs=inputs, outputs=outputs, dataset_id=dataset.id)

    print(f"Created '{DATASET_NAME}' with {len(EXAMPLES)} examples.")
    print(f"  ID:  {dataset.id}")


if __name__ == "__main__":
    create_dataset()
