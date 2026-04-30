import dearpygui.dearpygui as dpg
import os

def main():
    dpg.create_context()
    
    with dpg.window(label="Stochastic Battlefield - Setup Phase", width=600, height=400):
        dpg.add_text("Welcome to the AI Assignment 3: Stochastic Battlefield")
        dpg.add_text("Phase 1: Environment and Libraries Verified.")
        dpg.add_button(label="Close", callback=lambda: dpg.stop_dearpygui())

    dpg.create_viewport(title='Stochastic Battlefield', width=800, height=600)
    dpg.setup_dearpygui()
    dpg.show_viewport()
    dpg.start_dearpygui()
    dpg.destroy_context()

if __name__ == "__main__":
    main()
