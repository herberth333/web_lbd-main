# -*- coding: utf-8 -*-

# =============================================================================
# IMPORTS GERAIS (de ambos os arquivos)
# =============================================================================
import pandas as pd
import time
import unicodedata
import re
from datetime import datetime
import getpass

# Imports de Visualização
import matplotlib.pyplot as plt
import seaborn as sns

# Imports do Selenium para Extração
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

# =============================================================================
# NOVA SEÇÃO: IMPORTS PARA CONEXÃO COM BANCO DE DADOS
# =============================================================================
from sqlalchemy import create_engine


# =============================================================================
# PARTE 1: FUNÇÕES DE EXTRAÇÃO DE DADOS (Lógica do 2º arquivo)
# =============================================================================

def fazer_login(driver, username, password):
    """
    Função para automatizar o processo de login no X/Twitter.
    """
    print("Iniciando processo de login...")
    driver.get("https://twitter.com/login")

    try:
        # 1. Inserir o nome de usuário
        username_input = WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "input[name='text']"))
        )
        username_input.send_keys(username)
        username_input.send_keys(Keys.RETURN)
        print("Usuário inserido.")

        # 2. Inserir a senha
        password_input = WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "input[name='password']"))
        )
        password_input.send_keys(password)
        password_input.send_keys(Keys.RETURN)
        print("Senha inserida.")

        # 3. Esperar o login ser concluído e a página carregar
        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, 'a[data-testid="AppTabBar_Home_Link"]'))
        )
        print("Login realizado com sucesso!")
        return True

    except Exception as e:
        print(f"Erro durante o login: {e}")
        print("O X pode ter apresentado um CAPTCHA ou um passo de verificação adicional.")
        return False

def raspar_tweets(driver, termo_busca, num_tweets):
    """
    Após o login, busca por um termo e raspa os tweets da página.
    """
    print(f"\nIniciando busca por '{termo_busca}'...")
    url_busca = f"https://twitter.com/search?q={termo_busca}&src=typed_query&f=live"
    driver.get(url_busca)

    WebDriverWait(driver, 15).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, 'article[data-testid="tweet"]'))
    )
    print("Página de busca carregada.")
    
    dados_coletados = []
    ids_tweets_vistos = set()
    
    last_height = driver.execute_script("return document.body.scrollHeight")

    while len(dados_coletados) < num_tweets:
        tweets_na_tela = driver.find_elements(By.CSS_SELECTOR, 'article[data-testid="tweet"]')
        
        for tweet in tweets_na_tela:
            try:
                link_element = tweet.find_element(By.CSS_SELECTOR, 'a[href*="/status/"]')
                tweet_id = link_element.get_attribute('href')

                if tweet_id not in ids_tweets_vistos:
                    ids_tweets_vistos.add(tweet_id)

                    autor_usuario = tweet.find_element(By.CSS_SELECTOR, 'div[data-testid="User-Name"] span').text
                    conteudo_post = tweet.find_element(By.CSS_SELECTOR, 'div[data-testid="tweetText"]').text
                    data_publicacao = tweet.find_element(By.CSS_SELECTOR, 'time').get_attribute('datetime')
                    
                    try:
                        curtidas = tweet.find_element(By.CSS_SELECTOR, 'button[data-testid="like"] span').text
                    except:
                        curtidas = "0"
                    
                    try:
                        comentarios = tweet.find_element(By.CSS_SELECTOR, 'button[data-testid="reply"] span').text
                    except:
                        comentarios = "0"

                    try:
                        compartilhamentos = tweet.find_element(By.CSS_SELECTOR, 'button[data-testid="retweet"] span').text
                    except:
                        compartilhamentos = "0"

                    dados_coletados.append({
                        'autor_usuario': autor_usuario,
                        'conteudo_post': conteudo_post.replace('\n', ' '),
                        'data_publicacao': data_publicacao,
                        'curtidas': curtidas,
                        'comentarios': comentarios,
                        'compartilhamentos': compartilhamentos,
                        'hashtag_principal': termo_busca,
                        'seguidores': 0 
                    })
                    
                    if len(dados_coletados) % 10 == 0:
                        print(f"{len(dados_coletados)} tweets coletados...")

            except Exception:
                continue
        
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(2) 

        new_height = driver.execute_script("return document.body.scrollHeight")
        if new_height == last_height:
            print("Chegou ao fim da página ou não há mais tweets para carregar.")
            break
        last_height = new_height
            
    return dados_coletados[:num_tweets]


# =============================================================================
# PARTE 2: FUNÇÕES DE TRANSFORMAÇÃO E CARGA (Lógica do 1º arquivo)
# =============================================================================

def higienizar_texto(texto):
    """
    Remove acentos, caracteres especiais e converte para maiúsculo.
    """
    if not isinstance(texto, str):
        return texto
    nfkd_form = unicodedata.normalize('NFKD', texto)
    texto_sem_acento = "".join([c for c in nfkd_form if not unicodedata.combining(c)])
    texto_limpo = re.sub(r'[^a-zA-Z0-9\s]', '', texto_sem_acento)
    return texto_limpo.upper()

def classificar_categoria(hashtag):
    """
    Classifica uma hashtag em uma categoria geral.
    """
    temas_map = {
        '#VoleiNoSportTV': 'Assuntos do Momento', '#BrasilComBolsonaro' : 'Assuntos do Momento',
        '#futebol': 'ESPORTES', '#basquete': 'ESPORTES',
        '#tecnologia': 'TECNOLOGIA', '#ia': 'TECNOLOGIA', '#python': 'TECNOLOGIA',
        '#politica': 'POLITICA', '#eleicoes': 'POLITICA',
        '#noticias': 'GERAL', '#economia': 'GERAL'
    }
    return temas_map.get(hashtag, 'OUTROS')

def construir_data_warehouse(df_raw):
    """
    Cria as tabelas Dimensão e Fato a partir do DataFrame bruto.
    """
    # --- HIGIENIZAÇÃO E TRANSFORMAÇÃO INICIAL ---
    df_raw['curtidas'] = pd.to_numeric(df_raw['curtidas'], errors='coerce').fillna(0).astype(int)
    df_raw['comentarios'] = pd.to_numeric(df_raw['comentarios'], errors='coerce').fillna(0).astype(int)
    df_raw['compartilhamentos'] = pd.to_numeric(df_raw['compartilhamentos'], errors='coerce').fillna(0).astype(int)
    df_raw['data_publicacao'] = pd.to_datetime(df_raw['data_publicacao'])

    # --- CRIAÇÃO DAS DIMENSÕES ---

    # Dim_Autor
    df_autores = df_raw[['autor_usuario', 'seguidores']].drop_duplicates().reset_index(drop=True)
    df_autores['sk_autor'] = df_autores.index + 1
    dim_autor = df_autores[['sk_autor', 'autor_usuario', 'seguidores']]
    dim_autor.rename(columns={'autor_usuario': 'nome_usuario'}, inplace=True)
    
    # Dim_Tema
    df_temas = df_raw[['hashtag_principal']].copy()
    df_temas['categoria_geral'] = df_temas['hashtag_principal'].apply(classificar_categoria)
    df_temas['hashtag'] = df_temas['hashtag_principal'].apply(higienizar_texto)
    df_temas = df_temas[['hashtag', 'categoria_geral']].drop_duplicates().reset_index(drop=True)
    df_temas['sk_tema'] = df_temas.index + 1
    dim_tema = df_temas[['sk_tema', 'hashtag', 'categoria_geral']]

    # Dim_Tempo
    df_tempo = df_raw[['data_publicacao']].drop_duplicates().reset_index(drop=True)
    df_tempo['sk_tempo'] = df_tempo.index + 1
    df_tempo['data_completa'] = df_tempo['data_publicacao'] 
    df_tempo['dia'] = df_tempo['data_publicacao'].dt.day
    df_tempo['mes'] = df_tempo['data_publicacao'].dt.month
    df_tempo['ano'] = df_tempo['data_publicacao'].dt.year
    df_tempo['semana'] = df_tempo['data_publicacao'].dt.isocalendar().week.astype(int)
    df_tempo['dia_da_semana_num'] = df_tempo['data_publicacao'].dt.dayofweek 
    df_tempo['dia_da_semana_nome'] = df_tempo['data_publicacao'].dt.day_name(locale='pt_BR.utf8')
    df_tempo['hora'] = df_tempo['data_publicacao'].dt.hour
    df_tempo['minuto'] = df_tempo['data_publicacao'].dt.minute
    dim_tempo = df_tempo[['sk_tempo', 'data_completa', 'dia', 'mes', 'ano', 'semana', 'dia_da_semana_num', 'dia_da_semana_nome', 'hora', 'minuto']]

    # --- CRIAÇÃO DA TABELA FATO ---
    
    df_fato = df_raw.copy()
    df_fato = pd.merge(df_fato, dim_autor.rename(columns={'nome_usuario': 'autor_usuario'}), on=['autor_usuario', 'seguidores'])
    
    df_fato['hashtag_higienizada'] = df_fato['hashtag_principal'].apply(higienizar_texto)
    df_fato = pd.merge(df_fato, dim_tema.rename(columns={'hashtag': 'hashtag_higienizada'}), on='hashtag_higienizada')
    
    df_fato['data_publicacao_join'] = df_fato['data_publicacao'].dt.round('min')
    dim_tempo['data_completa_join'] = dim_tempo['data_completa'].dt.round('min')
    df_fato = pd.merge(df_fato, dim_tempo, left_on='data_publicacao_join', right_on='data_completa_join')
    
    fato_engajamento_posts = df_fato[[
        'sk_tempo', 'sk_autor', 'sk_tema',
        'curtidas', 'comentarios', 'compartilhamentos'
    ]]
    fato_engajamento_posts = fato_engajamento_posts.rename(columns={
        'sk_tempo': 'fk_tempo',
        'sk_autor': 'fk_autor',
        'sk_tema': 'fk_tema'
    })

    return {
        "fato_engajamento": fato_engajamento_posts,
        "dim_tempo": dim_tempo.drop(columns=['data_completa_join']),
        "dim_autor": dim_autor,
        "dim_tema": dim_tema
    }

# =============================================================================
# NOVA FUNÇÃO: SALVAR DADOS NO POSTGRESQL
# =============================================================================
def salvar_no_banco_de_dados(data_warehouse, engine):
    """
    Salva cada DataFrame do Data Warehouse como uma tabela no banco de dados.
    """
    print("\nIniciando processo de salvamento no banco de dados...")
    try:
        # Usamos um dicionário para mapear o nome do df para o nome da tabela
        mapeamento_tabelas = {
            "dim_autor": "dim_autor",
            "dim_tema": "dim_tema",
            "dim_tempo": "dim_tempo",
            "fato_engajamento": "fato_engajamento"
        }

        for nome_df, nome_tabela in mapeamento_tabelas.items():
            print(f"Salvando tabela '{nome_tabela}'...")
            df = data_warehouse[nome_df]
            # O método to_sql do pandas faz todo o trabalho pesado.
            # if_exists='replace' apaga a tabela se ela existir e a cria novamente.
            # Isso é útil para garantir que os dados estão sempre atualizados a cada execução.
            df.to_sql(nome_tabela, engine, if_exists='replace', index=False)
            print(f"Tabela '{nome_tabela}' salva com sucesso.")
        
        print("\n✅ Todos os dados foram salvos no PostgreSQL com sucesso!")

    except Exception as e:
        print(f"\n❌ Ocorreu um erro ao salvar os dados no banco: {e}")
        print("Verifique se as credenciais do banco estão corretas e se o banco 'twitter_dw' existe.")


# =============================================================================
# PARTE 3: FUNÇÕES DE VISUALIZAÇÃO DE DADOS (Lógica do 1º arquivo)
# =============================================================================

def plot_curtidas_ao_longo_do_tempo(dw):
    """Gráfico de linha: Evolução de curtidas ao longo do tempo."""
    print("\nGerando gráfico: Evolução de curtidas ao longo do tempo...")
    df_plot = pd.merge(dw['fato_engajamento'], dw['dim_tempo'], left_on='fk_tempo', right_on='sk_tempo')
    df_plot['ano_mes'] = df_plot['data_completa'].dt.to_period('M')
    curtidas_por_mes = df_plot.groupby('ano_mes')['curtidas'].sum().sort_index()

    plt.style.use('seaborn-v0_8-whitegrid')
    plt.figure(figsize=(12, 6))
    curtidas_por_mes.plot(kind='line', marker='o', color='royalblue')
    plt.title('Evolução de Curtidas ao Longo do Tempo', fontsize=16)
    plt.xlabel('Mês/Ano', fontsize=12)
    plt.ylabel('Total de Curtidas', fontsize=12)
    plt.xticks(rotation=45)
    plt.tight_layout()
    plt.show()

def plot_engajamento_por_tema(dw):
    """Gráfico de barras: Comparação de engajamento entre temas."""
    print("Gerando gráfico: Comparação de engajamento por tema...")
    df_plot = pd.merge(dw['fato_engajamento'], dw['dim_tema'], left_on='fk_tema', right_on='sk_tema')
    df_plot['engajamento_total'] = df_plot['curtidas'] + df_plot['comentarios'] + df_plot['compartilhamentos']
    engajamento_por_tema = df_plot.groupby('categoria_geral')['engajamento_total'].sum().sort_values(ascending=False)

    plt.figure(figsize=(10, 7))
    sns.barplot(x=engajamento_por_tema.index, y=engajamento_por_tema.values, palette='viridis')
    plt.title('Engajamento Total por Categoria de Tema', fontsize=16)
    plt.xlabel('Categoria', fontsize=12)
    plt.ylabel('Engajamento Total (Curtidas + Comentários + Shares)', fontsize=12)
    plt.xticks(rotation=45)
    plt.tight_layout()
    plt.show()

def plot_ranking_usuarios_influentes(dw, top_n=10):
    """Gráfico de barras horizontais: Ranking dos usuários mais influentes."""
    print(f"Gerando gráfico: Top {top_n} usuários mais influentes...")
    df_plot = pd.merge(dw['fato_engajamento'], dw['dim_autor'], left_on='fk_autor', right_on='sk_autor')
    df_plot['engajamento_total'] = df_plot['curtidas'] + df_plot['comentarios'] + df_plot['compartilhamentos']
    top_usuarios = df_plot.groupby('nome_usuario')['engajamento_total'].sum().nlargest(top_n).sort_values()

    plt.figure(figsize=(12, 8))
    sns.barplot(x=top_usuarios.values, y=top_usuarios.index, palette='plasma', orient='h')
    plt.title(f'Top {top_n} Usuários Mais Influentes (por Engajamento Total)', fontsize=16)
    plt.xlabel('Engajamento Total Acumulado', fontsize=12)
    plt.ylabel('Nome do Usuário', fontsize=12)
    plt.tight_layout()
    plt.show()
    
def plot_heatmap_engajamento_semana(dw):
    """Heatmap: Distribuição de engajamento por dia da semana e hora."""
    print("Gerando gráfico: Heatmap de engajamento por dia/hora...")
    df_plot = pd.merge(dw['fato_engajamento'], dw['dim_tempo'], left_on='fk_tempo', right_on='sk_tempo')
    df_plot['engajamento_total'] = df_plot['curtidas'] + df_plot['comentarios'] + df_plot['compartilhamentos']
    pivot = df_plot.pivot_table(
        values='engajamento_total',
        index='dia_da_semana_nome',
        columns='hora',
        aggfunc='sum',
        fill_value=0
    )
    dias_ordenados = ['Segunda-feira', 'Terça-feira', 'Quarta-feira', 'Quinta-feira', 'Sexta-feira', 'Sábado', 'Domingo']
    pivot = pivot.reindex(dias_ordenados)

    plt.figure(figsize=(18, 8))
    sns.heatmap(pivot, cmap='rocket_r', annot=False, fmt=".0f", linewidths=.5)
    plt.title('Heatmap de Engajamento por Dia da Semana e Hora do Dia', fontsize=16)
    plt.xlabel('Hora do Dia', fontsize=12)
    plt.ylabel('Dia da Semana', fontsize=12)
    plt.tight_layout()
    plt.show()

def plot_seguidores_vs_engajamento(dw):
    """Scatter plot: Relação entre número de seguidores e engajamento médio."""
    print("Gerando gráfico: Relação Seguidores vs. Engajamento Médio...")
    df_plot = pd.merge(dw['fato_engajamento'], dw['dim_autor'], left_on='fk_autor', right_on='sk_autor')
    df_plot['engajamento_total'] = df_plot['curtidas'] + df_plot['comentarios'] + df_plot['compartilhamentos']
    analise_autor = df_plot.groupby(['nome_usuario', 'seguidores'])['engajamento_total'].mean().reset_index()
    
    plt.figure(figsize=(10, 6))
    sns.scatterplot(data=analise_autor, x='seguidores', y='engajamento_total', alpha=0.7, s=100)
    plt.title('Relação entre Seguidores e Engajamento Médio por Post', fontsize=16)
    plt.xlabel('Número de Seguidores', fontsize=12)
    plt.ylabel('Engajamento Médio por Post', fontsize=12)
    plt.gca().xaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: format(int(x), ',')))
    plt.grid(True)
    plt.tight_layout()
    plt.show()


# =============================================================================
# FUNÇÃO PRINCIPAL (MAIN) - ORQUESTRA O PIPELINE COMPLETO
# =============================================================================
def main():
    """
    Função principal que orquestra todo o pipeline de forma sequencial.
    """
    print("Iniciando o pipeline de análise de dados do TwitterStat...")

    # --- PASSO 1: EXTRAÇÃO DE DADOS ---
    print("\n[FASE 1 de 4] Coletando dados do X/Twitter...")
    
    # --- Configurações da Extração ---
    X_USERNAME = input("Digite o nome de usuário da sua conta do X: ")
    X_PASSWORD = getpass.getpass("Digite a senha da sua conta do X: ")
    TERMOS_DE_BUSCA = ['#futebol', '#ia', '#tecnologia']
    NUM_TWEETS_POR_TERMO = 50

    # --- Execução da Extração ---
    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service)
    
    dados_brutos = pd.DataFrame() # Cria um DataFrame vazio para os resultados

    if fazer_login(driver, X_USERNAME, X_PASSWORD):
        todos_os_dados = []
        for termo in TERMOS_DE_BUSCA:
            dados_termo = raspar_tweets(driver, termo, NUM_TWEETS_POR_TERMO)
            todos_os_dados.extend(dados_termo)
            time.sleep(5)
        
        driver.quit()

        if not todos_os_dados:
            print("\nNenhum dado foi coletado. Encerrando o pipeline.")
            return

        # Converte a lista de dados para um DataFrame do Pandas
        dados_brutos = pd.DataFrame(todos_os_dados)
        
        print("\n--- Extração Concluída ---")
        print(f"Total de {len(dados_brutos)} tweets coletados.")
        # Opcional: Salvar os dados brutos como backup
        dados_brutos.to_csv('dados_extraidos.csv', index=False)
        print("✅ Dados brutos também foram salvos em 'dados_extraidos.csv' como backup.")

    else:
        print("Não foi possível realizar o login. Encerrando o script.")
        driver.quit()
        return # Encerra o script se o login falhar

    # --- PASSO 2: TRANSFORMAÇÃO E CARGA (ETL) ---
    print("\n[FASE 2 de 4] Transformando dados e construindo o Data Warehouse...")
    data_warehouse = construir_data_warehouse(dados_brutos)
    print("Data Warehouse criado com sucesso em memória:")
    print(f"   - Fato_EngajamentoPosts: {data_warehouse['fato_engajamento'].shape[0]} registros")
    print(f"   - Dim_Tempo: {data_warehouse['dim_tempo'].shape[0]} registros")
    print(f"   - Dim_Autor: {data_warehouse['dim_autor'].shape[0]} registros")
    print(f"   - Dim_Tema: {data_warehouse['dim_tema'].shape[0]} registros")

    # =============================================================================
    # NOVA ETAPA: CARGA DOS DADOS NO BANCO DE DADOS POSTGRESQL
    # =============================================================================
    print("\n[FASE 3 de 4] Carregando dados no PostgreSQL...")

    # --- Configurações do Banco de Dados ---
    db_user = 'postgres'
    db_password = '0424'
    db_host = 'localhost'
    db_port = '5432'
    db_name = 'Teste' # Nome do banco que você criou no pgAdmin

    # String de conexão
    connection_string = f"postgresql://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}"
    
    # Criar a "engine" de conexão
    engine = create_engine(connection_string)

    # Chamar a função para salvar os dados
    salvar_no_banco_de_dados(data_warehouse, engine)
    
    # --- PASSO 4: VISUALIZAÇÃO E ANÁLISE ---
    print("\n[FASE 4 de 4] Gerando visualizações a partir do Data Warehouse...")
    plot_curtidas_ao_longo_do_tempo(data_warehouse)
    plot_engajamento_por_tema(data_warehouse)
    plot_ranking_usuarios_influentes(data_warehouse)
    plot_heatmap_engajamento_semana(data_warehouse)
    plot_seguidores_vs_engajamento(data_warehouse)
    
    print("\nPipeline concluído com sucesso!")


if __name__ == '__main__':
    main()