from pathlib import Path
import streamlit as st
import api

st.set_page_config(page_title='ИИ-Генератор промптов', page_icon='📄', layout='centered')
st.markdown('<style>' + Path(__file__).with_name('style.css').read_text(encoding='utf-8') + '</style>', unsafe_allow_html=True)
st.markdown('<h1 class="page-title">ИИ-Генератор промптов</h1>', unsafe_allow_html=True)

try:
    taxonomy = api.taxonomy()
except RuntimeError as error:
    st.error(str(error))
    if st.button('Повторить подключение'):
        st.rerun()
    st.stop()

labels = {axis: {item['id']: item['label'].capitalize() for item in taxonomy[{'form':'forms','style':'styles','sphere':'spheres','length':'lengths'}[axis]]} for axis in ['form', 'style', 'sphere', 'length']}


def choose(axis, title, allowed=None):
    options = ['auto'] + [key for key in labels[axis] if allowed is None or key in allowed]
    return st.selectbox(title, options, format_func=lambda key: 'Автоматически' if key == 'auto' else labels[axis][key], key='choice_' + axis)


def run(payload):
    try:
        with st.spinner('Генерация документа...'):
            result = api.generate(payload)
        st.session_state.result = result
        st.session_state.document = result['text']
        st.session_state.last_payload = payload
        return True
    except RuntimeError as error:
        st.error(str(error))
        return False


with st.container(key='creation', border=True):
    st.subheader('Создание документа')
    task = st.text_area('Описание задачи', placeholder='Опишите, какой документ нужно создать...', height=200, max_chars=8000, label_visibility='collapsed')
    left, right = st.columns(2)
    with left:
        form = choose('form', 'Форма документа')
        allowed = next((item['styles_allowed'] for item in taxonomy['forms'] if item['id'] == form), None)
        style = choose('style', 'Стиль', allowed)
    with right:
        sphere = choose('sphere', 'Предметная область')
        length = choose('length', 'Объём')
    extra = st.text_area('Дополнительные требования', placeholder='Укажите дополнительные пожелания...', height=90)
    if st.button('✦ Сгенерировать документ', type='primary', use_container_width=True):
        combined = task.strip() + ('\n\nДополнительные требования:\n' + extra.strip() if extra.strip() else '')
        if not task.strip():
            st.warning('Введите описание документа.')
        elif len(combined) > 8000:
            st.warning('Описание вместе с требованиями должно содержать не более 8000 символов.')
        else:
            run({'task': combined, 'form': form, 'style': style, 'sphere': sphere, 'length': length})

if 'result' in st.session_state:
    with st.container(key='result_panel', border=True):
        st.subheader('Результат')
        result = st.session_state.result
        st.code(st.session_state.document, language=None, wrap_lines=True)
        a, b = st.columns(2)
        with a:
            st.download_button('Скачать TXT', st.session_state.document, file_name='document.txt', mime='text/plain', use_container_width=True)
        with b:
            if st.button('Повторить генерацию', use_container_width=True):
                if run(st.session_state.last_payload):
                    st.rerun()
        with st.expander('Выбранный промпт и параметры'):
            st.write(result.get('prompt_id', ''))
            for axis, value in result.get('params', {}).items():
                st.write({'form':'Форма', 'style':'Стиль', 'sphere':'Сфера', 'length':'Объём'}.get(axis, axis) + ': ' + labels.get(axis, {}).get(value, value))
        changes = st.text_area('Что необходимо изменить?', placeholder='Например: добавьте обращение, уберите повторы...', height=90, max_chars=7500)
        if st.button('Применить изменения', type='primary', use_container_width=True):
            if not changes.strip():
                st.warning('Укажите необходимые изменения.')
            elif len(st.session_state.document) > 20000:
                st.warning('Документ превышает допустимый объём.')
            else:
                payload = dict(st.session_state.last_payload)
                instruction = 'Переработай исходный документ, сохрани факты. Изменения: ' + changes.strip()
                payload.update(task=instruction, draft=st.session_state.document, fields={'body': instruction + '\n\nИсходный документ:\n' + st.session_state.document})
                if run(payload):
                    st.rerun()
        cols = st.columns(2)
        for col, target, title in zip(cols, ['short', 'long'], ['Сократить', 'Расширить']):
            with col:
                if st.button(title, use_container_width=True):
                    try:
                        with st.spinner('Редактирование...'):
                            edited = api.edit(st.session_state.document, result.get('params', {}).get('style', 'neutral'), target)
                        st.session_state.result = edited
                        st.session_state.document = edited['text']
                        st.rerun()
                    except RuntimeError as error:
                        st.error(str(error))
