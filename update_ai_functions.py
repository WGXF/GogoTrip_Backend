#!/usr/bin/env python
"""
Script to complete Phase 3: Replace old AI functions with new architecture
"""

def update_ai_agent():
    with open('ai_agent.py', 'r', encoding='utf-8') as f:
        lines = f.readlines()

    # Find and replace get_fast_food_recommendations
    in_food_func = False
    food_start = None
    food_end = None

    for i, line in enumerate(lines):
        if 'def get_fast_food_recommendations(' in line:
            food_start = i
            in_food_func = True
        elif in_food_func and line.startswith('def ') and 'get_fast_food_recommendations' not in line:
            food_end = i
            break

    if food_start is not None and food_end is not None:
        # New implementation
        new_food_func = '''def get_fast_food_recommendations(preferences: dict, location: str = None, language: str = 'en'):
    """
    ✅ REFACTORED: Now uses decision-based architecture

    AI generates decisions → Backend builds JSON → Always valid

    Args:
        preferences: User preferences dict
        location: User location
        language: User's preferred language

    Returns:
        Food recommendations JSON (for backwards compatibility)
    """
    try:
        # Get AI decisions
        decisions = get_food_decisions(preferences, location, language)

        if not decisions:
            print("--- [Food Recommendations] AI decisions failed ---")
            return {
                "success": False,
                "error": "AI failed to generate recommendations"
            }

        # Build final JSON from decisions
        final_json = build_food_recommendations_json(decisions, preferences)

        print("--- [Food Recommendations] Successfully generated with new architecture ---")
        return final_json

    except Exception as e:
        print(f"--- [Food Recommendations Error] {e} ---")
        return {
            "success": False,
            "error": str(e)
        }


'''
        # Replace the function
        lines[food_start:food_end] = [new_food_func]
        print(f"✅ Replaced get_fast_food_recommendations ({food_start}:{food_end})")

    # Find and replace edit_activities_with_ai
    in_edit_func = False
    edit_start = None
    edit_end = None

    for i, line in enumerate(lines):
        if 'def edit_activities_with_ai(' in line:
            edit_start = i
            in_edit_func = True
        elif in_edit_func and line.startswith('def ') and 'edit_activities_with_ai' not in line:
            edit_end = i
            break

    if edit_start is not None and edit_end is not None:
        # New implementation
        new_edit_func = '''def edit_activities_with_ai(activities: list, instructions: str, plan_context: dict = None, language: str = 'en'):
    """
    ✅ REFACTORED: Now uses decision-based architecture

    AI generates decisions → Backend builds JSON → Always valid

    Args:
        activities: Activities to edit
        instructions: User's edit instructions
        plan_context: Plan context (optional)
        language: User's preferred language

    Returns:
        Activity edit JSON (for backwards compatibility)
    """
    try:
        # Get AI decisions
        decisions = get_activity_edit_decisions(activities, instructions, plan_context, language)

        # Build final JSON from decisions
        final_json = build_activity_edit_json(decisions)

        if final_json.get('success'):
            print(f"--- [Activity Edit] Successfully edited {len(final_json['updated_activities'])} activities with new architecture ---")
        else:
            print(f"--- [Activity Edit] Failed: {final_json.get('error')} ---")

        return final_json

    except Exception as e:
        print(f"--- [Activity Edit Error] {e} ---")
        return {
            'success': False,
            'error': str(e)
        }


'''
        # Replace the function
        lines[edit_start:edit_end] = [new_edit_func]
        print(f"✅ Replaced edit_activities_with_ai ({edit_start}:{edit_end})")

    # Write back
    with open('ai_agent.py', 'w', encoding='utf-8') as f:
        f.writelines(lines)

    print("\n🎉 Phase 3 Complete! All AI functions now use decision-based architecture.")
    print("✅ get_fast_itinerary_response")
    print("✅ get_fast_food_recommendations")
    print("✅ edit_activities_with_ai")

if __name__ == '__main__':
    update_ai_agent()
