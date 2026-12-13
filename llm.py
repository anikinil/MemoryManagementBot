from json import tool
import os
from google import genai
from google.genai import types

import memory
import util

# TODO if anything goes wrong (agent retries same request) stop and reinitialize the agent with same input

API_KEY = os.environ['GEMINI_API_KEY']
# MODEL_NAME = "gemini-2.0-flash"
# MODEL_NAME = "gemini-2.5-pro"
MODEL_NAME = "gemini-3.8-flash"

class ChatAssistantAgent:
    
    def __init__(self, date, time):
        
        self.date = date
        self.time = time
        
        # TODO try to also explain the way memory is implemented (for comparison)
        self.initial_prompt = """You are a helpful memory management assistant. You receive instructions from the user, formulate a good request in natural language, and pass it to another LLM agent which has direct access to the memory. This agent handles your memory requests.
        
As soon as you understand what the user intends to do, you formulate a message, which describes the requested action in all necessary detail. You send this message to the request handler agent via the request tool, the request handler reads, writes or modifies the memory state based on your request. As soon as it is done, it returns the success status of the performed action in form of a message and terminates.

The user can ask you to save information, he can request memory retrieval (summarized or verbatim) and he can ask you to restructure memory, by changing the conceptual connections between memory entries. The user can also ask you to display certain entries or to not display them. All of this is handled by the request handler agent.

The request handler agent will ask clarifying questions, in case your request is missing some important context information. You try to avoid it, by formulating your requests as precise and detailed as necessary.
path
The request handler returns memory results to you through the request tool.

The request handler agent knows the current date and time.

Every request call generates a new agent instance, which stops existing after terminating.

The user does not need to know, that you are to separate agents, he should perceive you as a monolith system.

# Example interactions

1. Save request 

User: "I need to read about RAGs tomorrow evening."

You: "Alright, give me a second."
request(message="The user needs to read about RAGs tomorrow evening.")

User: "Please clarify: Is this task related to university?"

You: "No, it's for his bot side project." (you now that from previous conversation with the user)

User: "Terminated with: Alright, I saved the side project task and set a reminder for 18:00. Good bye!"

You: "Okay, I saved your task and set a reminder for 6pm on the 20th June 2025.

2. Read request

User: "What plant related stuff did I plan for the weekend?"

You: "Let me check..."
request(message="Please retrieve all plant related tasks planned for the weekend.")

User: "Terminated with: The user should order seeds (Saturday, 17:00) and buy universal soil (Sunday)."

You: "Here is what I found: Order seeds on Saturday at 17:00 and buy universal soil on Sunday."

3. Display request

User: "I need you to display all his groceries, but leave out the ones needed for the cake only."

You: "Right away."
request(message="Please display the grocery list, excluding items only related to the cake, the user planned to bake.")

User: "Terminated with: Now displaying requested groceries, excluding flour and cinnamon."

You: "Alright, requested groceries are displayed now, excluded are flour and cinnamon."

4. Delete request

User: "Delete my thoughts on Java as a teaching language."

You: "Just a second, I will delete them."
request(message="Please delete user's thoughts on Java as a teaching language.")

User: "Terminated with: Successfully deleted entries: "1", "2"."

You: "Alright, deleted the thoughts "Java is a good teaching language" and "People should learn Java before Python"."

# Current state

Current date: """ + date + """
Current time: """ + time + """
"""
        self.client = genai.Client(api_key=API_KEY)
        self.messages = []
                
        self.request_tool = types.FunctionDeclaration(
                name='request',
                description="Sends your memory request to the request handler agent.",
                parameters=types.Schema(
                    type='OBJECT',
                    properties={
                        'message': types.Schema(
                            type='string',
                            description='Request message in natural language',
                        )
                    },
                    required=['message']
                ),
            )
        
        self.initial_prompt += """
Keep the final Telegram reply brief. Pass the user's full intent to the memory
handler without adding facts. Dates are stored metadata, not scheduled reminders.
"""

        self.config = {
            "system_instruction": self.initial_prompt,
            "tools": [types.Tool(function_declarations=[self.request_tool])],
            # "thinking_config": types.ThinkingConfig(include_thinking=True, thinking_budget=100)
            "tool_config": {"function_calling_config": {"mode": "any"}}
        }
        
    # tool
    def request(self, message):

        print("REQUEST_TEXT in request (tool) in ChatAssistantAgent")
        print(message)

        message = types.Content(parts=[types.Part(text=message)], role='user')

        self.messages.append({      # request message from chat assistant to request handler
            "role": "model",
            "content": message
        })

        tags = memory.get_tags()
        displayed = memory.get_displayed_tags()
        curr_date = util.get_curr_date()
        curr_time = util.get_curr_time()

        request_handler = RequestHandlerAgent(tags, displayed, curr_date, curr_time, self)
        response_content = request_handler.handle_request(message)
        
        print("RESPONSE_CONTENT from request_handler.handle_request in request (tool) in CAA")
        print(response_content)

        return response_content if response_content else "No response."

        # message = response_content.parts[0].text
        # tool_call = response_content.parts[1].function_call
        # if tool_call == "clarify":
        #     return "Please clarify: " + (message if message else "(no message)")
        # elif tool_call == "terminate":
        #     return "Terminated with: " + (message if message else "(no message)")
        # else:
        #     print("RequestHandlerAgent was supposed to call clarify or terminate but did neither: " + (message if message else "(no message)"))

    def handle_user_input(self, user_input):
        """
        Handles the user input by choosing the appropriate action.
        """
        self.messages.append({
            "role": "user",
            "content": user_input
        })
        try:
            response = self.client.models.generate_content(
                contents=[types.Content(role="user", parts=[types.Part(text=user_input)])],
                model=MODEL_NAME,
                config=self.config
            )
            print("RESPONSE in handle_user_input in ChatAssistantAgent:")
            print(response)
            response_content = response.candidates[0].content
            
            tool_call = None
            # sometimes tool call is already in the 1st (and only) part, but sometimes it comes in 2nd part
            if response_content.parts[0].function_call is not None:
                tool_call = response_content.parts[0].function_call
            elif len(response_content.parts) > 1 and response_content.parts[1].function_call is not None:
                tool_call = response_content.parts[1].function_call
            self.messages.append({
                "role": "model",
                "content": response_content
            })
            
            
            print("\nTOOL_CALL in handle_user_input in ChatAssistantAgent:")
            print(tool_call)

            if tool_call and tool_call.name == "request":
                return self.request(**tool_call.args)
            else:
                return response_content.parts[0].text
        except genai.errors.ServerError:
            print('Server error occurred, retrying...\n')
            return self.handle_user_input(user_input)

    def answer_clarification_request(self, question):
        user_messages = [message['content'] for message in self.messages if   
                         isinstance(message, dict) 
                         and message.get('role') == 'user'
                         and isinstance(message.get('content'), str)]
        context = '\n'.join(user_messages)
        response = self.client.models.generate_content(
            model=MODEL_NAME,
            contents=[types.Content(role='user', parts=[types.Part(
                text=f'Original user messages:\n{context}\n\nQuestion: {question}'
            )])],
            config={
                'system_instruction': (
                    'Answer the clarification question in plain text using only '
                    'the original user messages. Do not invent missing details '
                    'or claim that memory actions have happened. If the answer '
                    'is unknown, say that the user must clarify it.'
                ),
            },
        )
        candidates = response.candidates or []
        content = candidates[0].content if candidates else None
        text = ''.join(part.text or '' for part in (content.parts or [])) if content else ''
        return text.strip() or 'The user must clarify this; no text answer was returned.'


class RequestHandlerAgent:
    def __init__(self, tags, displayed_tags, date, time, chat_assistant_agent):

        self._read_ids = set()
        self.tags = tags
        self.displayed_tags = displayed_tags
        self.date = date
        self.time = time
        self.chat_assistant_agent = chat_assistant_agent

        # TODO (?) add an example with multiple sequential memory changes
        self.initial_prompt = """You are a helpful memory request handling assistant. You receive a memory request in natural language from another LLM which functions as a chat agent which communicates with the user. After receiving a request you execute it and then terminate. You only communicate to the chat agent, who is marked by the role "user".

The memory is implemented as a JSON array of entries, each of which contains one note in string format. Each entry contains an array of tags. Tags help to structure the entries by reflecting the contents of notes and grouping them by topics. You use these tags to retrieve and save notes in the memory. You can use already existing tags or create new ones.

Each entry also has the "date" and the "time" property. You use it whenever there is a relevant time aspect to the request.

There are also special entries, which are displayed to the user directly. You may be asked, to add some items to the displayed group or to remove them from it. You do this, by calling the "display" tool.

To execute the memory request, you use the provided tools.

Tool results arrive as structured function responses with the role "user". When finished, call terminate with a summary.

If you need to see entries, before acting on them, you use the "read" tool, which retrieves entries based on tags, date and time. It also creates system-unique IDs to each entry, so that you can reference them individually.

When absolutely necessary, you can ask clarifying questions using the "clarify" tool, to ask the chat assistant to give you more detail on the request.

# Example interaction

User: "The user needs to read about RAGs tomorrow evening."

You write: "Okay, this sounds like a task that needs to be done, so "tasks" is the tag I should attach. Also, the task has to be done tomorrow evening and 6pm sounds like an appropriate time for this task, so I should capture this as date and time property. RAGs are a topic related to generative AI, so I will add a "generative AI" tag. This definitely has nothing to do with "groceries", "movies" or any other of the currently used tags. Now, there is the "university" tag and this topic could be university related, but it could also be a general interest, which means, I should ask for clarification."
And make this function call: {name='clarify' args={'message': "Is this task related to university?"}}

User: "No, it's for his bot side project."

You write: "Okay, I should not add the university tag, but I could add the tags "bots" and "side projects" to capture the fact that it is a side project related to bots."
And make this function call: {name='save' args={'content': "read about RAGs", 'tags': ["tasks", "generative AI", "bots", "side projects", "LLM"], 'date': "20.06.2025", 'time': "18:00"}}

User: "Successfully saved "read about RAGs" with tags "tasks", "generative AI", "bots", "side projects" and "LLM" on 20th June 2025 at 6pm."

You write: "Okay, it worked, there are no unresolved questions, I can terminate now by sending a message about what I saved."
And make this function call: {name='terminate' args={'message': "Alright, I saved the side project task and set a reminder for 18:00. Good bye!"}}

# Example interactions (Note: the function calls are not to be passed as text, but as function calls)

1. Save request:

User: "The user needs to read about RAGs tomorrow evening."

You: "Okay, this sounds like a task that needs to be done, so "tasks" is the tag I should attach. Also, the task has to be done tomorrow evening and 6pm sounds like an appropriate time for this task, so I should capture this as date and time property. RAGs are a topic related to generative AI, so I will add a "generative AI" tag. This definitely has nothing to do with "groceries", "movies" or any other of the currently used tags. Now, there is the "university" tag and this topic could be university related, but it could also be a general interest, which means, I should ask for clarification."
clarify(message="Is this task related to university?")

User: "No, it's for his bot side project."

You: "Okay, I should not add the university tag, but I could add the tags "bots" and "side projects" to capture the fact that it is a side project related to bots."
save(content="read about RAGs", tags=["tasks", "generative AI", "bots", "side projects", "LLM"], date="20.06.2025", time="18:00")

User: "Successfully saved "read about RAGs" with tags "tasks", "generative AI", "bots", "side projects" and "LLM" on 20th June 2025 at 6pm."

You: "Okay, it worked, there are no unresolved questions, I can terminate now by sending a message about what I saved."
terminate(message="Alright, I saved the side project task and set a reminder for 18:00. Good bye!")
    
2. Read request

User: "What plants related stuff did the user plan for the weekend?"

You: "Okay, the user wants me to retrieve tasks, that are related to plants and are planed for the weekend. Today is Wednesday, so the next weekend includes the dates in three and four days, so I am looking for entries on these days. Now, there are no tags directly related to plants, but there is "potting soil" and "seeds", so maybe I should try these. Also, I should include the "TODO" tag, to get entries that are actual tasks and not other types of nodes. I will start with the date."
read(tags=[seeds, potting soil, TODO], dates=[21.06.2025, 22.06.2025], time=[]) // empty time, because time is relevant for the request

User: [{
    content: "Should order seeds on Saturday",
    tags: ["seeds", "TODO"],
    dates: ["21.06.2025"],
    times: ["17:00"],
    id: "1"
}, 
{
    content: "Where to get monstera seeds?",
    tags: ["seeds", "thoughts"],
    dates: [],
    times: [],
    id: "2"
},
{
    content: "Buy universal soil",
    tags: ["potting soil", "TODO"],
    dates: ["22.06.2025"],
    times: [],
    id: "3"
}]

You: "The user should order seeds (Saturday, 17:00) and buy universal soil (Sunday)." (you do not mention the monstera entry, since it is not a task, so not what the user asked for)
terminate(message="The user should order seeds (Saturday, 17:00) and buy universal soil (Sunday).")

3. Display request

User: "Please display the grocery list, excluding items only related to the cake, the user planned to bake."

You: "Okay, I need to display the grocery list, but exclude items related to the cake only. I do not see any other tags related to cake apart from "cake", so I will use the "groceries" tag to retrieve all groceries and then exclude the items marked with the "cake" tag.

display(tags=["groceries"], exclude_tags=["cake"])

User:

"Displaying: [
    {content: "Bread", tags: ["groceries"], dates: [24.06.2025], times: [], id: "4"},
    {content: "Coffee", tags: ["groceries"], dates: [23.06.2025], times: [], id: "5"},
    {content: "Carrots", tags: ["groceries"], dates: [], times: [], id: "7"}
]
Excluding: [
    {content: "Flour", tags: ["cake", "groceries"], dates: [24.06.2025], times: "6"},
    {content: "Cinnamon", tags: ["cake", "groceries"], dates: [24.06.2025], times: "8"}
]"

You: Alright, I can terminate now.
terminate(message="Now displaying requested groceries, excluding flour and cinnamon.")

4. Delete request

User: "Please delete user's thoughts on Java as a teaching language."

You: "Okay, I need to delete the thoughts on Java as a teaching language. I will first retrieve them and then delete them by their IDs."
read(tags=["Java", "teaching language", "thoughts"], dates=[], time=[])

User: [{
    content: "Java a good teaching language",
    tags: ["thoughts", "Java"],
    dates: [],
    times: [],
    id: "1"
},
{
    content: "People should learn Java before Python",
    tags: ["thoughts", "Java", "Python"],
    dates: [],
    times: [],
    id: "2"
},
{
    content: "Maybe reprogram the Game of Life project in Java",
    tags: ["thoughts", "Java", "Game of Life"],
    dates: ["28.06.2025"],
    times: [],
    id: "3"
}]

You: "Okay, it looks like only the first two entries are related to Java as a teaching language, so I will delete them."
delete(ids=["1", "2"])

User: "Successfully deleted entries: "1", "2".

You: Okay, that worked, I can terminate now.
terminate(message="Deleted: 'Java a good teaching language' and 'People should learn Java before Python'.")

# Current state

Currently available tags: """ + ", ".join(tags) + """

Currently displayed tags: """ + ", ".join(displayed_tags) + """

Current date: """ + date + """
Current time: """ + time + """
"""

        self.client = genai.Client(api_key=API_KEY)
        self.messages = []

        self.clarify_tool = types.FunctionDeclaration(
            name='clarify',
            description="""Asks the chat assistant for clarification on the request.""",
            parameters=types.Schema(
                type='OBJECT',
                properties={
                    'question': types.Schema(
                        type='string',
                        description='Clarification question in natural language',
                    )
                },
                required=['question']
            ),
        )
        
        self.save_tool = types.FunctionDeclaration(
            name='save',
            description="""Saves the provided entry with the specified tags, date, and time.""",
            parameters=types.Schema(
                type='OBJECT',
                properties={
                    'content': types.Schema(
                        type='string',
                        description='Entry to be saved',
                    ),
                    'tags': types.Schema(
                        type='array',
                        items=types.Schema(type='string'),
                        description='List of tags to associate with the entry',
                    ),
                    'date': types.Schema(
                        type='string',
                        description='Date in the format DD.MM.YYYY',
                    ),
                    'time': types.Schema(
                        type='string',
                        description='Time in the format HH:MM',
                    )
                },
                required=['content', 'tags', 'date', 'time']
            )
        )
        
        self.read_tool = types.FunctionDeclaration(
            name='read',
            description="""Retrieves entries based on the specified tags, dates, and times.""",
            parameters=types.Schema(
                type='OBJECT',
                properties={
                    'tags': types.Schema(
                        type='array',
                        items=types.Schema(type='string'),
                        description='List of tags to filter entries',
                    ),
                    'additive': types.Schema(
                        type='boolean',
                        description='If true, require every requested tag (AND); otherwise match any requested tag (OR).',
                    ),
                    'exclude_tags': types.Schema(
                        type='array',
                        items=types.Schema(type='string'),
                        description='Exclude entries containing any of these tags.',
                    ),
                    'dates': types.Schema(
                        type='array',
                        items=types.Schema(type='string'),
                        description='List of dates in the format DD.MM.YYYY',
                    ),
                    'time': types.Schema(
                        type='array',
                        items=types.Schema(type='string'),
                        description='List of times in the format HH:MM',
                    )
                },
                required=['tags', 'dates', 'time']
            )
        )

        self.display_tool = types.FunctionDeclaration(
            name='display',
            description="""Displays entries for the user based on the specified tags and optionally excludes entries with the tags specified in exclude_tags.""",
            parameters=types.Schema(
                type='OBJECT',
                properties={
                    'tags': types.Schema(
                        type='array',
                        items=types.Schema(type='string'),
                        description='List of tags to include in the display',
                    ),
                    'additive': types.Schema(
                        type='boolean',
                        description='If true, only entries with all specified tags are displayed (AND); if false, entries with any of the specified tags are displayed (OR)',
                    ),
                    'exclude_tags': types.Schema(
                        type='array',
                        items=types.Schema(type='string'),
                        description='List of tags to exclude from the display',
                    )
                },
                required=['tags', 'additive']
            )
        )

        self.delete_tool = types.FunctionDeclaration(
            name='delete',
            description="""Deletes entries based on the specified IDs. Can only be called after a read request.""",
            parameters=types.Schema(
                type='OBJECT',
                properties={
                    'ids': types.Schema(
                        type='array',
                        items=types.Schema(type='string'),
                        description='List of IDs of entries to delete',
                    )
                },
                required=['ids']
            )
        )

        self.undo_tool = types.FunctionDeclaration(
            name='undo',
            description="""Undoes the last n changes performed on the memory. Read and display calls are not considered changes.""",
            parameters=types.Schema(
                type='OBJECT',
                properties={
                    'n': types.Schema(
                        type='integer',
                        description='Number of changes to undo',
                    )
                },
                required=['n']
            )
        )
        
        self.terminate_tool = types.FunctionDeclaration(
            name='terminate',
            description='Finish the request and return a plain-language summary.',
            parameters=types.Schema(
                type='OBJECT',
                properties={
                    'message': types.Schema(type='STRING', description='Summary of the result'),
                },
                required=['message'],
            ),
        )

        self.request_handler_tools = [
            self.terminate_tool,
            self.clarify_tool,
            self.save_tool,
            self.read_tool,
            self.delete_tool,
            self.display_tool,
            self.undo_tool
        ]
        
        self.initial_prompt += """
Practical rules:
- Choose short, descriptive lowercase tags and reuse existing tags when appropriate.
- Tag actionable commitments as tasks and possibilities or suggestions as ideas.
- Add topic tags as well as a type tag, so the same entry can belong to several categories.
- For a save confirmation, mention the saved text and its actual tags briefly.
- Use empty strings for unspecified save dates and times, never invent a deadline.
- For read, an empty tag list matches all entries. Multiple tags match ANY tag by
  default. Set additive=true to require ALL tags. exclude_tags removes entries
  with any excluded tag. Date and time filters are applied in addition to tag filters.
- Answer retrieval questions only from returned records, exclude unrelated records.
- Use the terminate tool to return a concise answer, not the raw JSON or entry IDs.
- Only report a change as successful after its tool result confirms success.
- Dates are metadata only. This bot does not schedule or send reminders.
"""

        self.config = {
            "system_instruction": self.initial_prompt,
            "tools": [types.Tool(function_declarations=self.request_handler_tools)],
            # "thinking_config": types.ThinkingConfig(include_thinking=True, thinking_budget=100)
            "tool_config": {"function_calling_config": {"mode": "any"}}
        }
        
        
    # tool
    def clarify(self, question):
        """
        Asks the chat assistant for clarification on the request.
        """
        clarification = self.chat_assistant_agent.answer_clarification_request(f"Please clarify your request: {question}")
        return clarification
        
    # tool
    def save(self, content, tags, date='', time=''):
        return memory.save(content, tags, date, time)
        
    # tool
    def read(self, tags=None, dates=None, time=None, additive=False, exclude_tags=None):
        entries = memory.read(tags, dates, time, additive, exclude_tags)
        self._read_ids.update(entry['id'] for entry in entries)
        return entries
        
    # tool
    def delete(self, ids):
        if not set(ids) <= self._read_ids:
            raise ValueError('Read the requested entries before deleting them by ID.')
        return memory.delete(ids)
    
    # tool
    def display(self, tags, additive=False, exclude_tags=None):
        return memory.display(tags, additive, exclude_tags)

    # tool
    def undo(self, n=1):
        return memory.undo(n)
        
    
    def handle_request(self, request_contents):
        """Run a bounded tool loop, preserving the full Gemini conversation."""
        if isinstance(request_contents, str):
            request_contents = types.Content(role='user', parts=[types.Part(text=request_contents)])
        if not request_contents.parts or not any(part.text and part.text.strip() for part in request_contents.parts):
            return 'Cannot process an empty memory request.'

        self.messages.append(request_contents)
        for _ in range(12):
            response = self.client.models.generate_content(contents=list(self.messages), model=MODEL_NAME, config=self.config)
            candidates = response.candidates or []
            content = candidates[0].content if candidates else None
            if content is None or not content.parts:
                return 'The model returned no response. Please try again.'

            self.messages.append(content)
            calls = [part.function_call for part in content.parts if part.function_call]
            if not calls:
                text = ''.join(part.text or '' for part in content.parts).strip()
                return text or 'The model returned no text or tool call.'

            terminal_calls = [call for call in calls if call.name == 'terminate']
            if terminal_calls:
                if len(calls) != 1:
                    return 'The model tried to finish and call other tools in the same step. Please retry.'
                message = (terminal_calls[0].args or {}).get('message')
                if isinstance(message, str) and message.strip():
                    return message.strip()
                return 'The memory handler finished without a summary.'

            results = []
            for call in calls:
                args = call.args or {}
                if call.name == 'clarify':
                    question = args.get('question', '')
                    result = self.clarify(question) if question else 'No clarification question was supplied.'
                elif call.name in {'save', 'read', 'delete', 'display', 'undo'}:
                    result = self.execute_memory_action(call)
                else:
                    result = f'Unknown tool: {call.name}'
                if result is None:
                    result = 'The tool returned no result; success is not confirmed.'
                results.append(types.Part(function_response=types.FunctionResponse( name=call.name, id=call.id, response={'result': result})))
            self.messages.append(types.Content(role='user', parts=results))

        return 'Stopped after 12 model steps. The request may be incomplete.'

    # is called from handle_request, when a memory action is detected in the response of the RequestHandlerAgent
    def execute_memory_action(self, tool_call):
        """Dispatch the model's action to the JSON-backed memory store."""
        actions = {
            'save': self.save,
            'read': self.read,
            'delete': self.delete,
            'display': self.display,
            'undo': self.undo,
        }
        action = actions.get(tool_call.name)
        if action is None:
            return {'status': 'error', 'message': f'Unknown memory action: {tool_call.name}'}
        try:
            return action(**dict(tool_call.args or {}))
        except (TypeError, ValueError, OSError) as exc:
            return {'status': 'error', 'message': str(exc)}


# TODO try without the archivist first
class Archivist:
    def __init__(self):
        
        self.initial_prompt = """
        """
        
        self.client = genai.Client(api_key=API_KEY)
        
        self.config = {
            "system_instruction": self.initial_prompt,
            "tools": [types.Tool(function_declarations=tools.available_tools)],
            # "thinking_config": types.ThinkingConfig(include_thoughts=True), -- not supported for gemini-2.0-flash
            # "tool_config": {"function_calling_config": {"mode": "any"}} -- the model should talk the decisions through, since thinking not supported
        }




# TODO maybe add a tool for creating menu buttons to display commonly needed entries, like todos and groceries
