import streamlit as st

st.set_page_config(page_title="Sigma Test")

st.title("Sigma Expense Portal")
st.success("Streamlit is working!")

username = st.text_input("Username")
password = st.text_input("Password", type="password")

if st.button("Login"):
    st.write("Login button is working!")