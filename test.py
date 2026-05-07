#!/usr/bin/env python3
import asyncio
import chromadb
import httpx
from chromadb.config import Settings
from typing import List, Dict

TARGET_QUESTION = "Правила оформления и представления документов на награждение государственными наградами и поощрениями Президента РФ"
EMBED_URL = "http://localhost:11434/api/embeddings"
MODEL_NAME = "frida"

async def embed(text: str) -> List[float]:
    """Генерирует эмбеддинг через Ollama"""
    payload = {"model": MODEL_NAME, "prompt": f"search_document: {text}"}
    async with httpx.AsyncClient(timeout=60.0) as client:
        r = await client.post(EMBED_URL, json=payload)
        r.raise_for_status()
        data = r.json()
    embedding = data.get("embedding")
    if not embedding:
        raise ValueError(f"Failed to get embedding: {data}")
    return embedding

async def test_chroma_connection(client) -> bool:
    try:
        print("🔗 Проверка подключения к ChromaDB...")
        collections = client.list_collections()
        print(f"✅ Подключено. Найдено коллекций: {len(collections)}")
        return True
    except Exception as e:
        print(f"❌ Ошибка подключения: {e}")
        return False

async def test_collection_exists(client) -> bool:
    try:
        print("\n📚 Проверка наличия коллекции 'qa_collection'...")
        collection = client.get_collection("qa_collection")
        count = collection.count()
        print(f"✅ Коллекция найдена. Документов: {count}")
        return True
    except Exception as e:
        print(f"❌ Коллекция не найдена: {e}")
        return False

async def test_query(client) -> Dict:
    """Выполняет поиск по таргетному вопросу"""
    try:
        print(f"\n🔍 Поиск по вопросу: '{TARGET_QUESTION}'")
        collection = client.get_collection("qa_collection")
        
        # Генерируем эмбеддинг вопроса
        q_emb = await embed(TARGET_QUESTION)
        print(f"   Размерность эмбеддинга: {len(q_emb)}")
        
        # Передаем готовый эмбеддинг (не query_texts!)
        res = collection.query(
            query_embeddings=[q_emb],
            n_results=10,
            include=["documents", "metadatas", "distances"]
        )
        
        return res
    except Exception as e:
        print(f"❌ Ошибка при поиске: {e}")
        import traceback
        traceback.print_exc()
        return None

async def analyze_results(results: Dict) -> bool:
    if not results:
        return False
    
    docs = results.get("documents", [[]])[0]
    metas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]
    
    print("\n📄 Результаты поиска:")
    print("=" * 80)
    
    found_target = False
    best_match = None
    best_distance = float('inf')
    
    for i, (d, m, dist) in enumerate(zip(docs, metas, distances), 1):
        question = m.get('question', 'N/A')
        category = m.get('category', 'N/A')
        answer = m.get('answer', d)  # Сначала ищем answer в метаданных, если нет - берем doc
        
        print(f"\n{i}. 📌 Расстояние: {dist:.4f}")
        print(f"   📂 Категория: {category}")
        print(f"   ❓ Вопрос: {question[:150]}...")
        print(f"   💬 Ответ:\n{answer[:500]}...")
        print("-" * 80)
        
        # Проверяем совпадение с таргетным вопросом
        if TARGET_QUESTION.lower() in question.lower():
            found_target = True
            best_match = {
                "question": question,
                "answer": answer,
                "category": category,
                "distance": dist
            }
        
        # Запоминаем лучший результат (минимальное расстояние)
        if dist < best_distance:
            best_distance = dist
            if not best_match:
                best_match = {
                    "question": question,
                    "answer": answer,
                    "category": category,
                    "distance": dist
                }
    
    print("\n" + "=" * 80)
    print("📋 ИТОГОВЫЙ РЕЗУЛЬТАТ:")
    print("=" * 80)
    
    if found_target:
        print("✅ SUCCESS — The target question was found!")
        print(f"\n❓ Вопрос: {best_match['question']}")
        print(f"📂 Категория: {best_match['category']}")
        print(f"💬 Ответ:\n{best_match['answer']}")
        return True
    else:
        print("⚠️  Точный вопрос не найден, но вот самый похожий результат:")
        print(f"\n❓ Вопрос: {best_match['question']}")
        print(f"📂 Категория: {best_match['category']}")
        print(f"🔍 Релевантность: {best_distance:.4f}")
        print(f"💬 Ответ:\n{best_match['answer']}")
        return False

async def main():
    print("=" * 80)
    print("🚀 RAG Knowledge Base Test Suite")
    print("=" * 80)
    
    client = chromadb.HttpClient(
        host="localhost",
        port=8001,
        settings=Settings(allow_reset=False)
    )
    
    if not await test_chroma_connection(client):
        print("\n💡 Убедитесь, что ChromaDB запущен на localhost:8001")
        return
    
    if not await test_collection_exists(client):
        print("\n💡 Убедитесь, что данные загружены в ChromaDB")
        return
    
    results = await test_query(client)
    
    if results:
        success = await analyze_results(results)
        if success:
            print("\n🎉 ВСЕ ТЕСТЫ ПРОЙДЕНЫ!")
        else:
            print("\n✅ Поиск работает, найден похожий результат")
    
    print("=" * 80)

if __name__ == "__main__":
    asyncio.run(main())