import os
import sqlite3
from langchain_google_genai import ChatGoogleGenerativeAI
from typing import Annotated
from typing_extensions import TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.checkpoint.memory import MemorySaver
from langchain_groq import ChatGroq

# 🔑 Configure your Gemini Key
os.environ["GROQ_API_KEY"] = ""  # Replace with your actual API key

# ===============================
# 📊 State Definition
# ===============================
class State(TypedDict):
    messages: Annotated[list, add_messages]

# ===============================
# 🧠 LLM - GEMINI 2.0 FLASH
# ===============================
from langchain_groq import ChatGroq
llm = ChatGroq(model="llama-3.3-70b-versatile")

# ===============================
# 🛠 TOOLS
# ===============================

def check_stock(product: str = None) -> str:
    """Check stock of a product or list all products. Use this when user asks about stock levels or inventory."""
    try:
        conn = sqlite3.connect("billing.db")
        c = conn.cursor()
        
        if product:
            c.execute("SELECT name, stock, threshold FROM products WHERE name LIKE ?", (f"%{product}%",))
            result = c.fetchone()
            
            if result:
                name, stock, threshold = result
                status = "⚠️ LOW STOCK" if stock <= threshold else "✅ OK"
                conn.close()
                return f"Stock of {name}: {stock} units (Threshold: {threshold}) - Status: {status}"
        
        # If no product specified or not found, list all
        c.execute("SELECT name, stock, threshold FROM products")
        products = c.fetchall()
        conn.close()
        
        if not products:
            return "No products in inventory. Please add products first."
        
        result = "📦 Current Inventory:\n\n"
        for name, stock, threshold in products:
            status = "⚠️ LOW" if stock <= threshold else "✅ OK"
            result += f"• {name}: {stock} units (min: {threshold}) - {status}\n"
        
        return result
        
    except Exception as e:
        return f"Error checking stock: {str(e)}"


def order_product(product: str, quantity: int) -> str:
    """Order a specific quantity of a product from the cheapest supplier."""
    try:
        conn = sqlite3.connect("billing.db")
        c = conn.cursor()
        
        # Find the product
        c.execute("SELECT name FROM products WHERE name LIKE ?", (f"%{product}%",))
        product_result = c.fetchone()
        
        if not product_result:
            conn.close()
            return f"Product '{product}' not found."
        
        actual_product_name = product_result[0]
        
        # Find suppliers
        c.execute("""
            SELECT supplier_name, price_per_unit
            FROM suppliers
            WHERE product_name=?
        """, (actual_product_name,))
        suppliers = c.fetchall()
        
        if not suppliers:
            conn.close()
            return f"No suppliers available for {actual_product_name}."
        
        supplier, price = min(suppliers, key=lambda x: x[1])
        total = price * quantity
        
        c.execute("""
            INSERT INTO orders(product_name, supplier_name, quantity, total_price, status)
            VALUES (?, ?, ?, ?, ?)
        """, (actual_product_name, supplier, quantity, total, "Pending"))
        conn.commit()
        
        # Update stock
        c.execute("UPDATE products SET stock = stock + ? WHERE name = ?", (quantity, actual_product_name))
        conn.commit()
        conn.close()
        
        return f"✅ Ordered {quantity} units of {actual_product_name} from {supplier} at ${price:.2f}/unit. Total: ${total:.2f}"
        
    except Exception as e:
        return f"Error ordering product: {str(e)}"


def maintain_inventory() -> str:
    """Check all products and automatically reorder items that are below threshold."""
    try:
        conn = sqlite3.connect("billing.db")
        c = conn.cursor()
        c.execute("SELECT name, stock, threshold FROM products")
        products = c.fetchall()
        
        if not products:
            conn.close()
            return "No products in inventory."
        
        messages = []
        low_stock_items = []
        
        for name, stock, threshold in products:
            if stock <= threshold:
                low_stock_items.append(name)
                qty = max(threshold * 2, 10)
                msg = order_product(name, qty)
                messages.append(f"📦 {name}: {msg}")
        
        conn.close()
        
        if messages:
            summary = f"Found {len(low_stock_items)} low-stock items\n\n"
            return summary + "\n".join(messages)
        else:
            return "✅ All products have sufficient stock levels."
            
    except Exception as e:
        return f"Error maintaining inventory: {str(e)}"

# ===============================
# 🤖 Agent Setup
# ===============================

tools = [check_stock, order_product, maintain_inventory]

# Bind tools to LLM
llm_with_tools = llm.bind_tools(tools)

# ===============================
# 🔄 Node Definitions
# ===============================

def tool_calling_llm(state: State):
    """Node that calls the LLM with tools"""
    return {"messages": [llm_with_tools.invoke(state["messages"])]}

# ===============================
# 📊 Build Graph
# ===============================

builder = StateGraph(State)

# Add nodes
builder.add_node("tool_calling_llm", tool_calling_llm)
builder.add_node("tools", ToolNode(tools))

# Add edges
builder.add_edge(START, "tool_calling_llm")
builder.add_conditional_edges(
    "tool_calling_llm",
    tools_condition
)
builder.add_edge("tools", "tool_calling_llm")

# Compile graph with memory
memory = MemorySaver()
graph = builder.compile(checkpointer=memory)

# ===============================
# 💬 Chat Interface
# ===============================

def chat_with_ai(message: str, thread_id: str = "1") -> str:
    """Main chat function to interact with the AI agent"""
    config = {"configurable": {"thread_id": thread_id}}
    
    try:
        system_prompt = """You are a helpful inventory management assistant. 
        
When users ask about stock or inventory:
- Use check_stock() to show inventory (it lists all products if no specific product given)
- Use order_product() when they want to order something
- Use maintain_inventory() to check and reorder low stock items

Be friendly and concise."""
        
        events = graph.stream(
            {"messages": [
                ("system", system_prompt),
                ("user", message)
            ]},
            config,
            stream_mode="values"
        )
        
        final_response = None
        for event in events:
            if event["messages"]:
                final_response = event["messages"][-1]
        
        if final_response:
            if hasattr(final_response, 'content'):
                return final_response.content
            elif isinstance(final_response, dict):
                return final_response.get('content', str(final_response))
            else:
                return str(final_response)
        
        return "No response generated."
    
    except Exception as e:
        error_msg = str(e)
        if "API key" in error_msg or "api_key" in error_msg.lower():
            return "❌ Error: Invalid or missing Google API key. Please set your API key in ai_agent.py"
        elif "quota" in error_msg.lower():
            return "❌ Error: API quota exceeded."
        else:
            return f"❌ Error: {error_msg}"

# ===============================
# 🧪 Test Function
# ===============================

if __name__ == "__main__":
    print("🤖 AI Agent Test - Gemini 2.0 Flash")
    print("="*50)
    
    # Setup test data
    conn = sqlite3.connect("billing.db")
    c = conn.cursor()
    
    try:
        c.execute("INSERT OR IGNORE INTO products(name, stock, threshold) VALUES ('Apples', 5, 20)")
        c.execute("INSERT OR IGNORE INTO products(name, stock, threshold) VALUES ('Bananas', 100, 30)")
        c.execute("INSERT OR IGNORE INTO suppliers(product_name, supplier_name, price_per_unit) VALUES ('Apples', 'FreshFarms', 1.50)")
        c.execute("INSERT OR IGNORE INTO suppliers(product_name, supplier_name, price_per_unit) VALUES ('Bananas', 'TropicalSupply', 0.80)")
        conn.commit()
        print("✅ Test data ready")
    except:
        pass
    
    conn.close()
    
    # Test
    print("\n" + "="*50)
    response = chat_with_ai("tell me the stock items")
    print(f"Test: 'tell me the stock items'")
    print(f"Response: {response}")
    print("="*50)
