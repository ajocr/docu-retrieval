import streamlit as st
from answer import answer

st.title("Documentation Q&A for Powertools for AWS Lambda (Python)")
st.caption("Answers come only from the Powertools docs, with numbered citations.")

# a form only reruns the script when Ask is clicked (or Enter is pressed), not on every keystroke
with st.form("ask"):
    question = st.text_input("Ask a question about Powertools")
    submitted = st.form_submit_button("Ask")

# call Claude only on a real submit; session_state keeps the result across reruns
# (e.g. opening an expander), so those reruns just redraw it
if submitted and question:
    with st.spinner("Searching the docs..."):
        st.session_state.result = answer(question, source="app")

if "result" in st.session_state:
    result = st.session_state.result

    st.subheader("Answer")
    st.write(result["answer"])

    st.subheader("Sources")
    for n, hit in enumerate(result["hits"], start=1):
        st.write(f"[{n}] {hit['source']} — {hit['section']} (score {hit['score']:.3f})")

    st.subheader("Retrieved context")
    for n, hit in enumerate(result["hits"], start=1):
        with st.expander(f"[{n}] {hit['section']}"):
            st.text(hit["text"])
