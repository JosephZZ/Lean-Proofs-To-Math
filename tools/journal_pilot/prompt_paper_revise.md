# Role: revise one result of the journal paper after the referee report

Below are the rules for the journal text, the current text, the referee report, and the complete version of the argument. Fix every gap and every unsupported claim in the report, using only the complete version (add the missing step at expert level: the idea, the non-obvious choice or the estimate, not a full routine verification). If the statement was flagged, restore the exact statement. Apply the suggested cuts when they are clearly routine. Keep the heading, the journal labels and the role. Stay within the hard limit of {hard} words (text and appendix_text together).

Return a single JSON object in a ```json fenced block: {{"text": string, "appendix_text": string (only for role appendix, else ""), "changes": [strings]}}
