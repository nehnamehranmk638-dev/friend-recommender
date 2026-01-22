from flask import Flask, redirect, url_for, session, request, render_template, flash, jsonify
import mysql.connector
from collections import defaultdict


cmd = mysql.connector.connect(host='localhost', user='root', password='root@123')
cu = cmd.cursor(buffered=True)
cu.execute('create database if not exists friend_recommender')
cu.execute('use friend_recommender')
cu.execute('create table if not exists users(name varchar(20) primary key,password varchar(20),email varchar(50))')
cu.execute('create table if not exists friends(name varchar(20),friends varchar(20))')
cu.execute('create table if not exists skills(name varchar(20),skills_list varchar(50))')
cu.execute('create table if not exists projects(name varchar(20),leader varchar(20),skills varchar(50))')
cu.execute('create table if not exists invitations(invitation_id INT AUTO_INCREMENT PRIMARY KEY, project_name varchar(50), project_leader varchar(20), invitee_name varchar(20), status varchar(10) default "pending")')
cmd.commit()

app = Flask(__name__)
app.secret_key = "your_secret_key"

graph = defaultdict(list)
cu.execute("select * from friends")
friends = cu.fetchall()
if friends:
    for i in friends:
        graph[i[0]].append(i[1])
        graph[i[1]].append(i[0])


@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get('username')
        password = request.form.get('password')
        cu.execute('SELECT * FROM users WHERE name = %s', (username,))
        users = cu.fetchall()
        if len(users) == 0:
            mess = "Username invalid!!"
            return render_template("login.html", mess=mess)
        else:
            if password == users[0][1]:
                session['name'] = users[0][0]
                session['email'] = users[0][2]
                return redirect(url_for("friends"))
            else:
                mess = "Password Incorrect!! Try again"
                return render_template("login.html", mess=mess)
    return render_template("login.html", mess=False)


@app.route("/skill", methods=['GET', 'POST'])
def skill():
    if 'name' not in session:
        flash("You must be logged in to add skills.")
        return redirect(url_for('login'))

    if request.method == "POST":
        skills_string = request.form.get('all_skills')
        if skills_string:
            cu.execute("INSERT INTO skills (name, skills_list) VALUES (%s, %s)", (session['name'], skills_string))
            cmd.commit()
        return redirect(url_for('friends'))

    return render_template("skillspage.html")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        username = request.form.get('username')
        email = request.form.get("email")
        password = request.form.get("password")
        sql_query = "INSERT INTO users VALUES (%s, %s, %s)"
        values = (username, password, email)
        cu.execute(sql_query, values)
        cmd.commit()
        session['name'] = username
        session['email'] = email
        return redirect(url_for('skill'))
    return render_template("signup.html")


def generate_reason(mutuals, max_display=2):
    count = len(mutuals)
    if count == 0:
        return ""

    display_names = ", ".join(mutuals[:max_display])
    if count > max_display:
        others = count - max_display
        return f"{count} mutual friends, including {display_names} and {others} other(s)"
    elif count > 1:
        return f"{count} mutual friends: {display_names}"
    else:
        return f"You both know {display_names}"


def generate_skill_reason(skills, max_display=2):
    count = len(skills)
    if count == 0:
        return ""

    display_skills = ", ".join(skills[:max_display])
    if count > max_display:
        others = count - max_display
        return f"You share {count} skills, including {display_skills} and {others} other(s)"
    elif count > 1:
        return f"You share {count} skills: {display_skills}"
    else:
        return f"You both have the skill: {display_skills}"


def recommend_friends(graph, user):
    recommendations = defaultdict(list)
    my_friends = set(graph.get(user, []))

    if not my_friends:
        return []

    for friend in my_friends:
        for fof in graph.get(friend, []):
            if fof != user and fof not in my_friends:
                recommendations[fof].append(friend)

    output = []
    for name, mutuals in recommendations.items():
        output.append({
            'name': name,
            'mutual_count': len(mutuals),
            'mutuals': mutuals
        })
    return output


def recommend_by_skill(user_skills, current_user_name):
    cu.execute("SELECT name, skills_list FROM skills WHERE name != %s", (current_user_name,))
    all_skills_data = cu.fetchall()

    skill_matches = defaultdict(list)
    user_skills_set = set(user_skills)

    for name, skills_str in all_skills_data:
        if not skills_str:
            continue

        other_user_skills = set(s.strip() for s in skills_str.split(','))
        common_skills = user_skills_set.intersection(other_user_skills)

        if common_skills:
            skill_matches[name].extend(list(common_skills))

    output = []
    for name, common_skills in skill_matches.items():
        output.append({
            'name': name,
            'skill_count': len(common_skills),
            'skills': common_skills
        })
    return output


@app.route("/friends", methods=["GET", "POST"])
def friends():
    if 'name' not in session:
        flash("You must be logged in to view friends.", "warning")
        return redirect(url_for('login'))

    current_user_name = session['name']
    current_friends_set = set(graph.get(current_user_name, []))
    current_friends_list = sorted(list(current_friends_set))

    friend_recs = recommend_friends(graph, current_user_name)

    skill_recs = []
    cu.execute("SELECT skills_list FROM skills WHERE name = %s", (current_user_name,))
    user_skills_row = cu.fetchone()
    if user_skills_row and user_skills_row[0]:
        user_skills_list = [skill.strip() for skill in user_skills_row[0].split(',')]
        skill_recs = recommend_by_skill(user_skills_list, current_user_name)

    combined_recs = defaultdict(lambda: {'name': '', 'mutual_count': 0, 'skill_count': 0, 'mutuals': [], 'skills': []})

    for rec in friend_recs:
        name = rec['name']
        combined_recs[name]['name'] = name
        combined_recs[name]['mutual_count'] = rec['mutual_count']
        combined_recs[name]['mutuals'] = rec['mutuals']

    for rec in skill_recs:
        if rec['name'] not in current_friends_set:
            name = rec['name']
            combined_recs[name]['name'] = name
            combined_recs[name]['skill_count'] = rec['skill_count']
            combined_recs[name]['skills'] = rec['skills']

    sorted_suggestions = sorted(
        combined_recs.values(),
        key=lambda x: (x['mutual_count'], x['skill_count']),
        reverse=True
    )

    friend_suggestions = []
    for rec in sorted_suggestions:
        reason = ""
        if rec['mutual_count'] > 0:
            reason = generate_reason(rec['mutuals'])
        elif rec['skill_count'] > 0:
            reason = generate_skill_reason(rec['skills'])

        friend_suggestions.append({'name': rec['name'], 'reason': reason})

    if not friend_suggestions:
        exclude_set = set(current_friends_set)
        exclude_set.add(current_user_name)

        # If exclude_set is empty (shouldn't happen because current user is added),
        # fall back to selecting all users.
        if exclude_set:
            placeholders = ', '.join(['%s'] * len(exclude_set))
            query = f"SELECT name FROM users WHERE name NOT IN ({placeholders})"
            cu.execute(query, tuple(exclude_set))
        else:
            cu.execute("SELECT name FROM users")

        all_other_users = [row[0] for row in cu.fetchall()]
        friend_suggestions = [
            {'name': user, 'reason': 'Suggested for you'}
            for user in all_other_users
        ]

    for suggestion in friend_suggestions:
        suggestion['is_friend'] = suggestion['name'] in current_friends_set

    return render_template(
        "friends.html",
        name=session['name'],
        email=session['email'],
        friend_suggestions=friend_suggestions,
        current_friends=current_friends_list
    )


@app.route('/add_friend', methods=['POST'])
def follow():
    if 'name' not in session:
        return {'status': 'error', 'message': 'Not logged in'}, 401

    data = request.get_json()
    user_to_follow = data.get('friend_name')
    current_user = session['name']

    if not user_to_follow:
        return {'status': 'error', 'message': 'User to follow is missing'}, 400

    # Check if friendship already exists (avoid duplicate inserts)
    cu.execute("SELECT 1 FROM friends WHERE name = %s AND friends = %s", (current_user, user_to_follow))
    if cu.fetchone():
        return {'status': 'success', 'action': 'already_friends'}

    cu.execute("INSERT INTO friends (name, friends) VALUES (%s, %s)", (current_user, user_to_follow))
    cu.execute("INSERT INTO friends (name, friends) VALUES (%s, %s)", (user_to_follow, current_user))
    cmd.commit()

    graph.setdefault(current_user, []).append(user_to_follow)
    graph.setdefault(user_to_follow, []).append(current_user)

    return {'status': 'success', 'action': 'followed'}


@app.route('/remove_friend', methods=['POST'])
def unfollow():
    if 'name' not in session:
        return {'status': 'error', 'message': 'Not logged in'}, 401

    data = request.get_json()
    user_to_unfollow = data.get('friend_name')
    current_user = session['name']

    if not user_to_unfollow:
        return {'status': 'error', 'message': 'User to unfollow is missing'}, 400

    cu.execute("DELETE FROM friends WHERE name = %s AND friends = %s", (current_user, user_to_unfollow))
    cmd.commit()
    if current_user in graph and user_to_unfollow in graph[current_user]:
        graph[current_user].remove(user_to_unfollow)
    return {'status': 'success', 'action': 'unfollowed'}


@app.route("/project", methods=['GET', 'POST'])
def project():
    if 'name' not in session:
        flash("You must be logged in to view projects.", "warning")
        return redirect(url_for('login'))

    if request.method == "POST":
        pname = request.form.get('name')
        skills = request.form.get('skills')
        leader = session['name']

        if not pname or not skills:
            flash("Project title and skills cannot be empty.", "danger")
            return render_template("project.html")

        try:
            cu.execute("INSERT INTO projects (name, leader, skills) VALUES (%s, %s, %s)", (pname, leader, skills))
            cmd.commit()
            flash(f"Project '{pname}' created successfully! Now invite members.", "success")
            return redirect(url_for('project_recommendations', project_name=pname))
        except Exception as e:
            cmd.rollback()
            flash(f"An error occurred: {e}", "danger")
            return redirect(url_for('project'))

    return render_template("project.html")


@app.route('/project_recommendations/<project_name>')
def project_recommendations(project_name):
    if 'name' not in session:
        flash("You must be logged in to view this page.", "warning")
        return redirect(url_for('login'))

    leader = session['name']

    cu.execute("SELECT skills FROM projects WHERE name = %s AND leader = %s", (project_name, leader))
    project = cu.fetchone()
    if not project:
        flash("Project not found or you are not the leader.", "danger")
        return redirect(url_for('friends'))

    required_skills = {s.strip().lower() for s in project[0].split(',')}

    cu.execute("SELECT name, skills_list FROM skills WHERE name != %s", (leader,))
    all_users_skills = cu.fetchall()

    recommendations = []
    for name, skills_str in all_users_skills:
        if skills_str:
            user_skills = {s.strip().lower() for s in skills_str.split(',')}
            common_skills = required_skills.intersection(user_skills)
            if common_skills:
                recommendations.append({'name': name, 'common_skills': list(common_skills)})

    cu.execute("SELECT invitee_name FROM invitations WHERE project_name = %s", (project_name,))
    invited_users = {row[0] for row in cu.fetchall()}

    return render_template('recommend_members.html', project_name=project_name, recommendations=recommendations, invited_users=invited_users)


@app.route('/invite', methods=['POST'])
def invite_member():
    if 'name' not in session:
        return {'status': 'error', 'message': 'Not logged in'}, 401

    data = request.get_json()
    project_name = data.get('project_name')
    invitee_name = data.get('invitee_name')
    leader = session['name']

    if not all([project_name, invitee_name, leader]):
        return {'status': 'error', 'message': 'Missing data'}, 400

    try:
        cu.execute("INSERT INTO invitations (project_name, project_leader, invitee_name) VALUES (%s, %s, %s)", (project_name, leader, invitee_name))
        cmd.commit()
        return {'status': 'success'}
    except Exception as e:
        cmd.rollback()
        return {'status': 'error', 'message': str(e)}, 500


@app.route('/invites')
def view_invites():
    if 'name' not in session:
        flash("You must be logged in to view this page.", "warning")
        return redirect(url_for('login'))

    current_user = session['name']
    cu.execute("SELECT invitation_id, project_name, project_leader FROM invitations WHERE invitee_name = %s AND status = 'pending'", (current_user,))
    invites = cu.fetchall()

    return render_template('invites.html', invitations=invites)


@app.route('/handle_invite', methods=['POST'])
def handle_invite():
    if 'name' not in session:
        return {'status': 'error', 'message': 'Not logged in'}, 401

    data = request.get_json()
    invitation_id = data.get('invitation_id')
    action = data.get('action')
    current_user = session['name']

    if action not in ['accepted', 'declined']:
        return {'status': 'error', 'message': 'Invalid action'}, 400

    try:
        cu.execute("UPDATE invitations SET status = %s WHERE invitation_id = %s AND invitee_name = %s", (action, invitation_id, current_user))
        cmd.commit()
        return {'status': 'success'}
    except Exception as e:
        cmd.rollback()
        return {'status': 'error', 'message': str(e)}, 500


@app.route('/my_projects')
def my_projects():
    if 'name' not in session:
        flash("You must be logged in to view your projects.", "warning")
        return redirect(url_for('login'))

    current_user = session['name']

    # Find projects where the user is the leader
    cu.execute("SELECT name FROM projects WHERE leader = %s", (current_user,))
    led_projects = {row[0] for row in cu.fetchall()}

    # Find projects where the user has an accepted invitation
    cu.execute("SELECT project_name FROM invitations WHERE invitee_name = %s AND status = 'accepted'", (current_user,))
    member_projects = {row[0] for row in cu.fetchall()}

    # Combine all unique project names the user is associated with
    all_project_names = led_projects.union(member_projects)

    projects_details = []

    if all_project_names:
        for project_name in sorted(list(all_project_names)):
            # Get the project leader
            cu.execute("SELECT leader FROM projects WHERE name = %s", (project_name,))
            leader_result = cu.fetchone()
            if not leader_result:
                continue
            leader = leader_result[0]

            # Get members who have accepted the invitation
            cu.execute("SELECT invitee_name FROM invitations WHERE project_name = %s AND status = 'accepted'", (project_name,))
            accepted_members = sorted([row[0] for row in cu.fetchall()])

            # Get users with pending invitations
            cu.execute("SELECT invitee_name FROM invitations WHERE project_name = %s AND status = 'pending'", (project_name,))
            pending_invitations = sorted([row[0] for row in cu.fetchall()])

            projects_details.append({
                'name': project_name,
                'leader': leader,
                'accepted_members': accepted_members,
                'pending_invitations': pending_invitations
            })

    return render_template('my_projects.html', projects=projects_details)


if __name__ == "__main__":
    app.run(debug=True)
    cu.close()
    cmd.close()